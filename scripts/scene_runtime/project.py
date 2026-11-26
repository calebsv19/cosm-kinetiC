"""Saved SR4 experiment. Observation is solver-free; resume preserves SR3 binding."""
from contextlib import closing
import json
import math
from pathlib import Path
import shutil
import sqlite3
from urllib.parse import quote

from .common import read, write, sha, require
from .heat_observation import observe
from .heat_binding import scene_binding, support_cells
from coupling.journal import Journal
from numeric_digest_stream import digest, sealed

SCHEMA = 'physics_scene_experiment/v1'


def local(root, name):
    p = root / name
    require(type(name) is str and not Path(name).is_absolute() and
            p.resolve().is_relative_to(root) and not any(x.is_symlink() for x in (p, *p.parents)),
            'project path escapes or uses symlink')
    return p


def database(path):
    require(path.is_file() and path.stat().st_size <= 100*1024**2, 'missing/bounded complete checkpoint')
    return sqlite3.connect('file:'+quote(str(path))+'?mode=ro', uri=True)


def create(output, descriptor, store, participants):
    # Full native validation precedes snapshot publication. Originals never mutate.
    from .heat_host import SceneHeat
    host = SceneHeat(descriptor, store)
    cp = host.inspect()
    root = Path(output).absolute()
    require(root == root.resolve() and not root.exists(), 'fresh project destination required')
    d = host.descriptor
    require(d['variant'] == 'reference', 'SR4 saved-project profile supports the reference recipe')
    require(not root.is_relative_to(Path(d['experiment'])) and not root.is_relative_to(Path(store).resolve()),
            'project destination overlaps source inputs')
    root.mkdir(parents=True)
    shutil.copytree(d['experiment'], root/'scene')
    shutil.copyfile(descriptor, root/'exchange.json')  # Keep original binding bytes.
    roles = read(participants)
    require(roles['scene_digest'] == d['scene_digest'], 'participant scene identity')
    (root/'recorded').mkdir()
    for name, item in roles['recorded_observers'].items():
        require(sha(item['path']) == item['sha256'], 'recorded observer changed')
        target = root/'recorded'/(name+'.json')
        shutil.copyfile(item['path'], target)
        item['path'] = str(target.relative_to(root))
    write(root/'participants.json', roles)
    (root/'joint').mkdir()
    with closing(database(Path(store)/'joint.sqlite3')) as src, closing(sqlite3.connect(root/'joint/joint.sqlite3')) as dst:
        src.backup(dst)
    # Static payloads are immutable. SQLite remains the one mutable accepted head.
    files = {str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file() and p.suffix != '.sqlite3'}
    with closing(database(root/'joint/joint.sqlite3')) as db:
        binding = json.loads(db.execute('SELECT binding FROM metadata').fetchone()[0])
    write(root/'experiment.json', sealed(dict(schema=SCHEMA, files=files,
          binding=binding, base_revision=cp['revision'], base_checkpoint_digest=cp['digest'],
          resume_descriptor='exchange.json', journal='joint/joint.sqlite3',
          observation_policy='exact_accepted_states_only',
          resume_policy='original_verified_SR3_engine_and_input_closure; no automatic rebinding')))
    return inspect(root)


def load(root):
    root = Path(root).absolute()
    require(root == root.resolve(), 'physical project root required')
    m = read(root/'experiment.json')
    require(m['schema'] == SCHEMA and m['digest'] == digest(m), 'project schema/integrity')
    require(m['observation_policy'] == 'exact_accepted_states_only', 'unsupported observation reconstruction')
    require(0 <= m['base_revision'] <= 32 and len(m['files']) <= 1024, 'bounded project')
    for name, value in m['files'].items():
        require(sha(local(root, name)) == value, 'project dependency changed: '+name)
    d = read(local(root, m['resume_descriptor']))
    require(d['scene_digest'] == read(root/'scene/result.json')['bundle_sha256'], 'saved scene identity')
    require(d['geometry_digest'] == sha(root/'scene/representations.json'), 'saved geometry identity')
    require(m['binding']['scene_runtime'] == scene_binding(d), 'saved scene binding')
    require(m['binding']['configuration'] == d['configuration'], 'saved physical recipe')
    return root, m, d


def history(root, m, d):
    journal = Journal(d['configuration'].get('journal_codec'))
    rows = []
    with closing(database(local(root, m['journal']))) as db:
        db.execute('BEGIN')  # One consistent read snapshot, no writes or workers.
        require(db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok', 'checkpoint database integrity')
        metadata = db.execute('SELECT binding,head FROM metadata').fetchall()
        require(len(metadata) == 1 and json.loads(metadata[0][0]) == m['binding'], 'checkpoint binding changed')
        head = metadata[0][1]
        require(type(head) is int and m['base_revision'] <= head <= d['configuration']['windows'], 'accepted head bound')
        parent = None
        for revision, payload in db.execute('SELECT revision,payload FROM checkpoints ORDER BY revision'):
            require(revision == len(rows) and revision <= head, 'checkpoint count/order')
            cp = journal.decode(payload)
            require(cp['revision'] == revision and cp['parent_digest'] == parent and
                    cp['digest'] == digest(cp) and cp['binding_digest'] == digest(m['binding']), 'checkpoint chain integrity')
            require(cp['fluid']['digest'] == digest(cp['fluid']) and
                    cp['fluid']['state']['digest'] == digest(cp['fluid']['state']), 'native gas integrity')
            o = observe(cp, d)
            require(o['time_ticks'] == revision*20 and o['ticks_per_second'] == 200 and
                    abs(o['time_s']-revision/10) < 1e-12, 'accepted exact time')
            if revision == m['base_revision']:
                require(cp['digest'] == m['base_checkpoint_digest'], 'saved baseline checkpoint changed')
            rows.append(cp); parent = cp['digest']
        require(len(rows) == head+1, 'missing accepted checkpoint')
        receipts = db.execute('SELECT id,identity,receipt FROM operations').fetchall()
        require(len(receipts) == head, 'accepted operation count')
        seen = set()
        for operation, identity, raw in receipts:
            r = json.loads(raw); rev = r['revision']
            require(1 <= rev <= head and rev not in seen and r['digest'] == digest(r) and
                    r['checkpoint_digest'] == rows[rev]['digest'] and
                    identity == digest(dict(revision=rev-1, operation=operation, binding=digest(m['binding']))),
                    'accepted operation receipt identity')
            seen.add(rev)
    return rows


def inspect(project, revision=None, region='sr_block/x_minus', time_ticks=None):
    root, m, d = load(project)
    geometry = read(root/'scene/representations.json')
    regions = [r['region_id'] for r in geometry['regions']]
    require(region in regions, 'unknown object/region')
    rows = history(root, m, d)
    if time_ticks is not None:
        require(type(time_ticks) is int and time_ticks % 20 == 0, 'only exact accepted snapshots; no fractional reconstruction')
        require(revision is None, 'choose revision or exact time')
        revision = time_ticks//20
    if revision is None: revision = len(rows)-1
    require(type(revision) is int and 0 <= revision < len(rows), 'unavailable accepted time')
    cp = rows[revision]; o = observe(cp, d)
    data = cp['fluid']['state']['data']
    mass = dict(cp['fluid']['budgets']['smoke_kg'])
    mass['independent_stored_kg'] = math.fsum(data['smoke_kg'])
    mass['independent_balance_kg'] = mass['independent_stored_kg']-(data['initial_smoke_kg']+
        data['input_smoke_kg']+mass['inflow']-mass['outflow']-mass['loss'])
    require(abs(mass['independent_stored_kg']-mass['stored']) <= 1e-18 and
            abs(mass['independent_balance_kg']) <= 1e-18, 'saved smoke mass balance')
    particle = read(root/'recorded/particle.json')
    require(particle['scene_digest'] == d['scene_digest'] and particle['geometry_digest'] == d['geometry_digest'],
            'recorded particle scene/geometry identity')
    require(int(particle['timebase']['ticks_per_second']) == 200, 'recorded particle timebase')
    local_tick = o['time_ticks']-int(particle['source_start_tick'])
    sample = next((s for s in particle['snapshots'] if s['ticks'] == local_tick), None)
    recorded = dict(role='separate_SR2_recorded_branch', consumes_this_sr3_run=False,
                    source_ticks=[180,240], rate=200, selected_local_tick=local_tick,
                    available=sample is not None, particles=sample['particles'] if sample else [],
                    reason='exact recorded sample' if sample else 'selected time is outside retained SR2 interval; no extrapolation')
    # X-Z slice through y=8: physical grid values, no generated field dynamics.
    indices = [x+16*(8+16*z) for z in range(16) for x in range(16)]
    mask = cp['fluid']['fields']['solid_mask']; support = support_cells(d)
    return dict(schema='physics_scene_experiment_inspection/v1', project_id=m['digest'],
        head=len(rows)-1, selected_revision=revision, observation=o, geometry=geometry,
        selected_region=region, region_ids=regions, participants=read(root/'participants.json'),
        recorded_particle=recorded,
        smoke_mass_kg=mass,
        kinetic_diagnostic=dict(stored_j=cp['fluid']['fields']['kinetic_stored_j'],
            ledger=cp['fluid']['fields']['kinetic_ledger_j'],
            authority='Fluid diagnostic; no reciprocal scene-wide momentum exchange'),
        participant_status=dict(fire='active',fluid='active',object='active_fluid_substate',
            particle='recorded_separate_branch',collision='recorded_diagnostic',render='read_only',
            thermal='unsupported_independent_participant',moving_boundary='disabled'),
        physical_state_digest=cp['digest'], observation_policy=m['observation_policy'],
        slice=dict(plane='x_z_at_y_0.53125_m', dimensions=[16,16],
                   energy_j=[data['energy_j'][q] for q in indices],
                   mask=[mask[q] for q in indices], support=[int(q in support) for q in indices]),
        times=[dict(revision=r['revision'],ticks=r['evidence']['window_ticks'][1],rate=200) for r in rows],
        limits=['Particle is the separate SR2 recorded branch, not this live gas history.',
                'Collision is the SR1 diagnostic; no gas impulse exchange.',
                'No independent Thermal engine, moving boundary, impact or fracture.'])


def save(project, output):
    inspect(project)
    source=Path(project).resolve();target=Path(output).absolute()
    require(target == target.resolve() and not target.exists() and not target.is_relative_to(source),
            'fresh saved copy outside source project required')
    shutil.copytree(source, target, ignore=lambda path,names: ['joint.sqlite3','joint.sqlite3-wal','joint.sqlite3-shm'] if Path(path)==source/'joint' else [])
    with closing(database(source/'joint/joint.sqlite3')) as src, closing(sqlite3.connect(target/'joint/joint.sqlite3')) as dst:
        src.backup(dst)
    return inspect(target)


def resume(project, expected_head, request_id):
    root, m, d = load(project)
    history(root, m, d)
    require(type(expected_head) is int and type(request_id) is str and 1 <= len(request_id) <= 128,
            'resume requires accepted predecessor and request identity')
    from .heat_host import SceneHeat
    host = SceneHeat(root/m['resume_descriptor'], root/'joint')
    require(host.binding == m['binding'], 'resume engine/input closure differs; inspection remains available')
    receipt = host.step(expected_head, request_id)
    return dict(inspection=inspect(root), receipt=receipt)
