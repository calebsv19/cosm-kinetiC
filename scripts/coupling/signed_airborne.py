"""Bounded signed airborne sensible heat transaction and native receipt check."""
import hashlib
import json
import math
from pathlib import Path

from atmosphere_attempt import retained_atmosphere, retained_directory
from build_owner import owned_worker
from numeric_digest_stream import sealed, strict_load
from open_atmosphere import accept_fields, validate as validate_open
from passive_atmosphere import ROOT, run_atmosphere_worker
from .solid_box import topology
from surface_sources.growth_fire_v1 import keys, number, require

SCHEMA = 'codework_signed_airborne_intake/v1'
KEY = 'signed_airborne'


def profile(request):
    boundary = request['boundary_policy']
    require(request['grid']==[16]*3 and request['length_m']==[1]*3 and
            request['momentum_dt_s']==.005 and
            request.get('solid_box',{}).get('schema')=='physics_sim_grounded_box/v1' and
            boundary['horizontal']=='ambient_open_xy' and
            boundary['vertical']=='solid_bottom_open_top' and
            'diagnostic_transport' not in request,
            'signed airborne grounded open gas profile')


def validate(request):
    ordinary = dict(request)
    ordinary.pop(KEY,None)
    validate_open(ordinary)
    profile(request)
    packet = request[KEY]
    keys(packet,('schema','cells'))
    require(packet['schema']==SCHEMA and request['state'] is not None and
            len(request['steps'])==20,'signed airborne requires one restored 20-step window')
    mask = topology(request)
    cells = packet['cells']
    require(type(cells) is list and 0<len(cells)<=5,'signed airborne support bound')
    data = request['state']['data']
    stored = data['energy_j']
    last = -1
    for row in cells:
        require(type(row) is list and len(row)==2,'signed airborne cell row')
        index,amount = row
        require(type(index) is int and last<index<len(mask) and not mask[index],
                'signed airborne invalid, duplicate, solid or out-of-range support')
        number(amount,-.02,.02)
        require(amount!=0. and stored[index]+amount>=0.,'signed airborne zero or insufficient gas energy')
        last = index
    net = math.fsum(amount for _,amount in cells)
    require(data['input_energy_j']+net>=0.,'signed airborne cumulative input bound')
    require(sources(request)['energy_j']+net>=0.,'signed airborne net window input bound')


def sources(request):
    return {key:math.fsum(math.fsum(step[key]) for step in request['steps'])
            for key in ('energy_j','smoke_kg')}


def settle(request, receipt, native_data):
    """Independently check the realized transaction before ordinary gas acceptance."""
    if KEY not in request:
        require(receipt is None,'unexpected signed airborne receipt')
        return None
    keys(receipt,('cells','accepted_j','input_before_j','input_after_j'))
    cells = request[KEY]['cells']
    rows = receipt['cells']
    require(type(rows) is list and len(rows)==len(cells),'native signed support count')
    old = request['state']['data']
    for row,(index,amount) in zip(rows,cells,strict=True):
        require(type(row) is list and len(row)==4,'native signed cell row')
        before = old['energy_j'][index]
        require(row==[index,amount,before,before+amount],'native signed per-cell identity')
    admitted = receipt['accepted_j']
    number(admitted,-.1,.1)
    realized = math.fsum(after-before for _,_,before,after in rows)
    # The native accumulator uses extended precision where the platform supports it.
    require(math.isclose(admitted,realized,rel_tol=1e-14,abs_tol=1e-18) and
            receipt['input_before_j']==old['input_energy_j'] and
            receipt['input_after_j']==old['input_energy_j']+admitted,
            'native signed receipt accounting')
    totals = sources(request)
    totals['energy_j'] += admitted
    native_input = native_data['input_energy_j']
    residual = math.fsum((native_input,-old['input_energy_j'],-totals['energy_j']))
    bound = 64*math.ulp(max(abs(native_input),abs(old['input_energy_j'])))
    require(abs(residual)<=bound,'native signed window input residual')
    return totals


@owned_worker(ROOT)
@retained_atmosphere(ROOT,'open')
def run(request, worker, *, expected_previous_worker_sha256=None):
    """Submit a signed packet or prove a selected zero-step worker handoff.

    The caller owns pending packet identity and joint checkpoint publication.
    """
    ordinary = dict(request)
    ordinary.pop(KEY,None)
    old = request.get('state')
    handoff = expected_previous_worker_sha256 is not None
    worker = Path(worker).resolve()
    worker_sha = hashlib.sha256(worker.read_bytes()).hexdigest()
    if handoff:
        validate_open(ordinary)
        profile(ordinary)
        require(KEY not in request and old is not None and not ordinary['steps'] and
                old['worker_sha256']==expected_previous_worker_sha256,
                'signed checkpoint handoff requires a selected zero-step checkpoint')
    else:
        validate(request)
        require(old['worker_sha256']==worker_sha,'checkpoint worker changed')
    native = dict(request,state=old['data'])
    source = Path(__file__).resolve()
    adapter = source.read_bytes()
    adapter_sha = hashlib.sha256(adapter).hexdigest()
    with retained_directory() as temp:
        directory = Path(temp)
        (directory/'signed_airborne_adapter.py').write_bytes(adapter)
        path = directory/'request.json'
        path.write_text(json.dumps(native,allow_nan=False,separators=(',',':')))
        limits = ordinary.get('resource_limits',{})
        require(path.stat().st_size<=limits.get('native_request_bytes',64*1024**2),
                'signed native request byte bound')
        limit = limits.get('native_output_bytes',64*1024**2)
        result_path = directory/'fields.json'
        result_path.write_bytes(run_atmosphere_worker(worker,path,limit))
        fields = strict_load(result_path,limit)
    require(hashlib.sha256(worker.read_bytes()).hexdigest()==worker_sha and source.read_bytes()==adapter,
            'signed airborne worker or adapter changed')
    receipt = fields.pop(KEY,None)
    totals = settle(request,receipt,fields['state'])
    result = accept_fields(ordinary,fields,worker_sha,source_totals=totals)
    if handoff:
        require(result['state']['data']==old['data'],'worker handoff changed native state')
    return sealed(dict(result,signed_airborne=receipt,signed_airborne_adapter_sha256=adapter_sha))
