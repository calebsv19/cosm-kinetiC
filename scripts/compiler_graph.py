"""Translate a bounded selected-compiler graph for the existing owned publisher."""
import json
from pathlib import Path


def direct_link_selection(trace, repo, output, temporary, source_count):
    """Separate driver-produced objects from persistent linker inputs.

    Clang alone receives this fresh private TMPDIR. Its intermediate objects
    are products of the separately bound source/header compilation, not reuse
    inputs. Every external selection and unsuccessful search remains recorded.
    Unexpected private inputs fail closed instead of being silently discarded.
    """
    from build_outputs import linker_dependency_records, validate_link_selection
    selection = linker_dependency_records(trace, repo, output)
    generated = [Path(p) for p in selection['selected'] if Path(p).is_relative_to(temporary)]
    if (len(generated) != source_count or any(p.parent != temporary or p.suffix != '.o' for p in generated)
            or any(Path(p).is_relative_to(temporary) for p in selection['absent'])):
        raise ValueError('Unclassified direct-link intermediate inputs')
    selection['selected'] = [p for p in selection['selected'] if Path(p) not in generated]
    validate_link_selection(selection)
    return selection


def escape(value):
    value = str(value)
    if any(c in value for c in '\n\r\0$;%|*?[]\\'):
        raise ValueError('Unsupported compiler dependency path')
    return value.replace(' ', '\\ ').replace('\t', '\\\t').replace('#', '\\#').replace(':', '\\:')


def fisics_dependency(graph, destination, target, command):
    sources = [Path(x).resolve() for x in command if x.endswith('.c')]
    if len(sources) != 1 or not graph.is_file() or graph.is_symlink():
        raise ValueError('Missing single-source compiler dependency graph')
    with graph.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('Compiler dependency graph exceeds bound')
    data = json.loads(raw)
    edges = data.get('edges') if isinstance(data, dict) else None
    if not isinstance(edges, list) or len(edges) > 10000:
        raise ValueError('Malformed compiler dependency edges')
    paths = set(sources)
    for edge in edges:
        if not isinstance(edge, dict) or not all(isinstance(edge.get(k), str) and edge[k] for k in ('from', 'to')):
            raise ValueError('Malformed compiler dependency edge')
        paths.update(Path(edge[k]).resolve(strict=True) for k in ('from', 'to'))
    if not all(p.is_file() for p in paths):
        raise ValueError('Unavailable compiler dependency')
    destination.write_text(escape(target) + ': ' + ' '.join(escape(p) for p in sorted(paths)) + '\n')


def clang_direct_dependencies(command, destination, target, temporary, supervise, descriptors):
    """Capture each direct source with its actual preprocessing options."""
    from build_outputs import dependency_syntax
    sources = list(dict.fromkeys(x for x in command if x.endswith(('.c', '.m', '.cc', '.cpp'))))
    flags = []; skip = False; explicit = set()
    for value in command:
        if skip:
            skip = False; continue
        if value in ('-o', '-framework', '-weak_framework', '-Xlinker', '-L', '-l', '-install_name', '-compatibility_version', '-current_version'):
            skip = True; continue
        if value in ('-dynamiclib', '-shared', '-bundle', '-pie', '-no-pie', '-rdynamic'):
            continue
        if value in sources:
            continue
        if value.endswith(('.o', '.a', '.dylib', '.so')):
            explicit.add(Path(value).resolve())
            continue
        if value.startswith(('-L', '-l', '-Wl,')):
            continue
        flags.append(value)
    paths = set()
    for index, source in enumerate(sources):
        graph = temporary / ('direct-' + str(index) + '.d')
        code = supervise(flags + [source, '-M', '-MF', str(graph), '-MQ', str(target)], descriptors)
        if code:
            return code
        if not graph.is_file() or graph.is_symlink() or graph.stat().st_size > 1024 * 1024:
            raise ValueError('Missing or excessive direct-source dependency graph')
        selected = dependency_syntax(Path.cwd(), Path(str(target)+'.inputs.d'), graph.read_text())
        if Path(source).resolve() not in {p.resolve() for p in selected}:
            raise ValueError('Direct-source graph omits its source')
        paths.update(selected)
    # Explicit archive/object inputs also affect direct-source publication.
    paths.update(explicit)
    destination.write_text(escape(target)+': '+' '.join(escape(p) for p in sorted(paths))+'\n')
    return 0
