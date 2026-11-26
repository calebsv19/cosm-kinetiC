#!/usr/bin/env python3
"""Independent camera/ray-box observation check and a lossless diagnostic overlay.

Reads SDL's 32-bit BMP. Cyan is the collision box; orange is the occupied gas
cell boundary. The native frame remains unchanged. No solver is invoked.
"""
import argparse
import math
from pathlib import Path
import struct
import sys
import zlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scene_runtime.common import read, require, write


def png(path,w,h,pixels):
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    raw=b''.join(b'\0'+bytes(pixels[3*w*y:3*w*(y+1)]) for y in range(h))
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>2I5B',w,h,8,2,0,0,0))+
                     chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--result',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    r=a.result;raw=(r/'render/frames/frame_0000.bmp').read_bytes()
    offset=struct.unpack_from('<I',raw,10)[0];w,h=struct.unpack_from('<ii',raw,18)
    require(w==320 and h==240 and struct.unpack_from('<H',raw,28)[0]==32 and struct.unpack_from('<I',raw,30)[0]==3,'SDL bitfield BMP profile')
    masks=struct.unpack_from('<4I',raw,54)
    require(masks[:3]==(0xff0000,0xff00,0xff),'RGB bitfield profile')
    pixels=[]
    for y in range(h):
        for x in range(w):
            b,g,red,_=raw[offset+4*((h-1-y)*w+x):offset+4*((h-1-y)*w+x+1)]
            pixels.extend((red,g,b))
    png(a.output/'native.png',w,h,pixels)
    camera=read(r/'render_summary.json')['evaluated_camera'];eye=camera['position']
    recipe=read(r/'compiled/scene_package.json')['recipe'];lo,hi=recipe['lower_m'],recipe['upper_m']
    center=[(x+y)/2 for x,y in zip(lo,hi)]
    def norm(v):
        length=math.sqrt(sum(x*x for x in v));return [x/length for x in v]
    def dot(a,b):return sum(x*y for x,y in zip(a,b))
    f=norm([b-a for a,b in zip(eye,center)]);right=norm([-f[1],f[0],0])
    up=[f[1]*right[2]-f[2]*right[1],f[2]*right[0]-f[0]*right[2],f[0]*right[1]-f[1]*right[0]]
    focal=h/(2*math.tan(math.radians(camera['fov_y'])/2))
    def project(point):
        v=[a-b for a,b in zip(point,eye)];depth=dot(v,f)
        return [w/2+focal*dot(v,right)/depth,h/2-focal*dot(v,up)/depth]
    expected=[]
    for y in range(h):
        for x in range(w):
            direction=[f[k]+((x+.5)-w/2)/focal*right[k]+(h/2-(y+.5))/focal*up[k] for k in range(3)]
            near,far=0.,float('inf')
            for k in range(3):
                if direction[k]==0:
                    if not lo[k]<=eye[k]<=hi[k]:far=-1
                else:
                    v=sorted(((lo[k]-eye[k])/direction[k],(hi[k]-eye[k])/direction[k]))
                    near=max(near,v[0]);far=min(far,v[1])
            expected.append(far>=near)
    # The authored review light is outside the camera. Background is uniform.
    background=pixels[:3]
    actual=[max(abs(pixels[3*i+k]-background[k]) for k in range(3))>8 for i in range(w*h)]
    mismatch=sum(a!=b for a,b in zip(expected,actual))
    require(mismatch<=200,f'native render / metric ray-box silhouette mismatch: {mismatch}, expected {sum(expected)}, actual {sum(actual)}')
    gas=read(r/'gas.json')['fields']['solid_mask'];cells=[(i%16,i//16%16,i//256) for i,v in enumerate(gas) if v]
    gas_lo=[min(p[k] for p in cells)/16 for k in range(3)]
    gas_hi=[(max(p[k] for p in cells)+1)/16 for k in range(3)]
    require(gas_lo==lo and gas_hi==hi,'occupied gas bounds differ')
    def line(a,b,color,radius):
        steps=max(1,round(max(abs(b[k]-a[k]) for k in range(2))))
        for step in range(steps+1):
            x,y=[round(a[k]+(b[k]-a[k])*step/steps) for k in range(2)]
            for dy in range(-radius,radius+1):
                for dx in range(-radius,radius+1):
                    if 0<=x+dx<w and 0<=y+dy<h:
                        at=3*((y+dy)*w+x+dx);pixels[at:at+3]=color
    from itertools import product
    corners=list(product(*zip(lo,hi)))
    for i,c in enumerate(corners):
        for j,d in enumerate(corners):
            if j>i and sum(x!=y for x,y in zip(c,d))==1:
                line(project(c),project(d),[0,230,255],2)
                line(project(c),project(d),[255,175,35],0)
    png(a.output/'representations.png',w,h,pixels)
    write(a.output/'projection.json',dict(native_foreground_pixels=sum(actual),metric_box_pixels=sum(expected),
          silhouette_mismatches=mismatch,allowed_boundary_pixels=200,gas_lower_m=gas_lo,gas_upper_m=gas_hi,
          overlay='cyan collision boundary; orange occupied gas boundary, same metric coordinates'))
    print('PASS native silhouette and coincident collision/gas boundaries',mismatch)


if __name__=='__main__':main()
