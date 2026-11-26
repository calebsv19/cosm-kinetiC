"""Create a revision-zero saved project with the qualified SR3 reference producer."""
from pathlib import Path
from tempfile import TemporaryDirectory

from desktop_replace import rename_exclusive
from . import heat_binding, project
from .common import read, require, sha
from .heat_host import SceneHeat


PRESET = 'fire-fluid-heat'
EVIDENCE = Path('docs/private_program_docs/simulation_programs/evidence')

# Identities from the strict reference qualification. A changed tool or fixture
# needs a new qualification before this preset can select it.
STRICT_WORKER_HASHES = (
    '81e513f54cfbca41116c823dcd465d7abcd31445e12d3d114f74fc4a77e952f5',  # Fire
    'd1ab6b0667a162dcc9ee87f7de7c40d8e00583c39462bfca64891e1586c34e75',  # Fluid
    '8cdb5540ce7e01bd879a1d3d998d67a6887622fcdfbb3bb1c743802ed80154d2',  # clock
)
DESCRIPTOR_SHA256 = '31c9b9c42a9a439154916266a11bdbfa5c9d6f893694109a6d9d785859ddbedd'
SCENE_RESULT_SHA256 = 'd64d987feaa46b06cf93d6e16a63ab08a3296b982fc1f15ba568d6fdbf5671e6'
PARTICIPANTS_SHA256 = '75ed758876efd42a1785cc015cb6a984efa79269d890b2ebefde014554e9145c'
REFERENCE_BINDING = 'f2ef90cb21490855ca4a152877122a34ffef819a3368ea32bd71bc20dfcc8573'


def evidence_directory():
    for parent in Path(__file__).resolve().parents:
        if (parent / EVIDENCE).is_dir():
            return parent / EVIDENCE
    raise ValueError(f'{PRESET} needs the qualified CodeWork input directory: {EVIDENCE}')


def verify_input(path, expected):
    require(sha(path) == expected, f'{PRESET} input differs from qualification: {path}')


def create(destination):
    evidence = evidence_directory()
    destination = Path(destination).absolute()
    require(destination == destination.resolve() and not destination.exists(),
            f'fresh physical project destination required: {destination}')
    require(not destination.is_relative_to(evidence), 'project destination overlaps qualified inputs')

    scene = evidence / 'sr1_20261123/experiment'
    verifier = scene.parent / 'tools/scene_bundle_tool'
    heat = evidence / 'sr3_20261123'
    participants = heat / 'participant_map.json'
    verify_input(scene / 'result.json', SCENE_RESULT_SHA256)
    verify_input(verifier, read(scene / 'result.json')['tools']['bundle'])
    verify_input(participants, PARTICIPANTS_SHA256)
    workers = read(heat / 'workers.json')['strict']
    require(isinstance(workers, list) and len(workers) == 4 and
            all(isinstance(path, str) and Path(path).is_absolute() for path in workers),
            'expected Growth checkout and three qualified strict worker paths')
    for executable, expected_hash in zip(workers[1:], STRICT_WORKER_HASHES, strict=True):
        verify_input(Path(executable), expected_hash)

    destination.parent.mkdir(parents=True, exist_ok=True)
    # Stage beside the destination so the final create-only rename stays on one
    # filesystem. The saved descriptor binds the durable scene and tool paths.
    with TemporaryDirectory(prefix='.fire-fluid-heat-', dir=destination.parent) as temporary:
        stage = Path(temporary)
        descriptor = stage / 'exchange.json'
        store = stage / 'initial-joint'
        heat_binding.create(descriptor, scene, verifier, workers)
        verify_input(descriptor, DESCRIPTOR_SHA256)
        host = SceneHeat(descriptor, store)
        require(host.binding_digest == REFERENCE_BINDING,
                'Fire–Fluid reference source, scene or producer binding differs from qualification')
        host.initialize()
        candidate = stage / 'project'
        inspection = project.create(candidate, descriptor, store, participants)
        require(inspection['head'] == 0, 'heat initialization did not produce revision zero')
        rename_exclusive(candidate, destination)
    return inspection
