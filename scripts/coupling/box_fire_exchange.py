"""Conservative oriented dual-area deposition from a stationary cuboid Fire surface."""
import math
from .solid_box import topology
from .open_boundaries import lateral
from .velocity import sample_mac


class BoxExchange:
    def __init__(self, surface, fluid):
        self.fluid = fluid
        self.grid = fluid['grid']
        self.count = math.prod(self.grid)
        mask = topology(fluid)
        spacing = surface.spacing
        if any(abs(extent/n-spacing)>1e-13 for n,extent in
               zip(self.grid,fluid['length_m'])):
            raise ValueError('box source requires coincident cubic gas cells')
        self.maps = {}
        self.tangents = {}
        for name,face in surface.faces.items():
            addresses = []
            self.tangents[name] = (face.u,face.v)
            w,h = surface.dimensions[name]
            for j in range(h):
                for i in range(w):
                    node = face.node(i,j)
                    candidates = []
                    # A clipped dual support intersects at most four tangential
                    # cells. Each intersection is exactly one quarter cell area.
                    for v in (j-1,j):
                        for u in (i-1,i):
                            if not (0<=u<w-1 and 0<=v<h-1):
                                continue
                            p = list(node)
                            p[face.axis] += -1 if face.side<0 else 0
                            p[face.u] = face.origin[face.u]+u
                            p[face.v] = face.origin[face.v]+v
                            if not all(0<=a<n for a,n in zip(p,self.grid)):
                                raise ValueError('oriented source outside gas grid')
                            x,y,z=p
                            q=(z*self.grid[1]+y)*self.grid[0]+x
                            interior=p[:]
                            interior[face.axis]-=face.side
                            xi,yi,zi=interior
                            qi=(zi*self.grid[1]+yi)*self.grid[0]+xi
                            if mask[q] or not mask[qi]:
                                raise ValueError('source must face gas across native solid boundary')
                            candidates.append((q,tuple((a+.5)*spacing for a in p)))
                    expected = surface.areas[name][j*w+i]
                    if not candidates or abs(len(candidates)*spacing**2/4-expected)>1e-14:
                        raise ValueError('oriented source dual area mismatch')
                    addresses.append(candidates)
            self.maps[name] = addresses

    def deposit(self, surface, consumed, fuel_kg_m2, heat_j_kg, smoke_kg_kg):
        energy, smoke = [0.]*self.count,[0.]*self.count
        receipts = {}
        for name, nodes in self.maps.items():
            mass = math.fsum(a*b*fuel_kg_m2 for a,b in zip(
                surface.areas[name],consumed[name],strict=True))
            for area, loss, addresses in zip(surface.areas[name],consumed[name],nodes,strict=True):
                delivered = area*loss*fuel_kg_m2/len(addresses)
                for q,_ in addresses:
                    energy[q] += delivered*heat_j_kg
                    smoke[q] += delivered*smoke_kg_kg
            receipts[name] = dict(fuel_kg=mass,heat_j=mass*heat_j_kg,smoke_kg=mass*smoke_kg_kg)
        for field,key in ((energy,'heat_j'),(smoke,'smoke_kg')):
            if not math.isclose(math.fsum(field),math.fsum(r[key] for r in receipts.values()),
                                rel_tol=1e-13,abs_tol=1e-15):
                raise ValueError('oriented source conservation')
        return energy,smoke,receipts

    def wind(self, state):
        velocity = state['data']['face_velocity_m_s']
        vectors = {}
        for name,nodes in self.maps.items():
            u,v = self.tangents[name]
            vectors[name] = []
            for addresses in nodes:
                samples = [sample_mac(velocity,self.grid,self.fluid['length_m'],point,
                            solid_floor=True,lateral_open=lateral(self.fluid),_validated=True)
                           for _,point in addresses]
                vectors[name].append([math.fsum(s[axis] for s in samples)/len(samples) for axis in (u,v)])
        return vectors
