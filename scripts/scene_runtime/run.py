#!/usr/bin/env python3
"""Closed local saved-experiment actions, shared by native UI and headless clients."""
import argparse
import json
import sqlite3
import subprocess
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scene_runtime import project
from scene_runtime.common import write, require


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--project', type=Path)
    source.add_argument('--chemistry-record', type=Path, help='observe an accepted calcite chamber run')
    p.add_argument('--operation', choices=('create','inspect','resume','save','render'), required=True)
    p.add_argument('--preset',choices=('fire-fluid-heat',),help='initialize a new reference experiment at tick zero')
    p.add_argument('--descriptor',type=Path);p.add_argument('--store',type=Path);p.add_argument('--participants',type=Path)
    p.add_argument('--revision',type=int);p.add_argument('--time-ticks',type=int)
    p.add_argument('--region',default='sr_block/x_minus')
    p.add_argument('--expected-head',type=int);p.add_argument('--request-id')
    p.add_argument('--output',type=Path);p.add_argument('--renderer',type=Path)
    p.add_argument('--observer-growth-root',type=Path,help='trusted local Growth exporter checkout for a relocated render')
    p.add_argument('--response',type=Path)
    a = p.parse_args(); result = {}; code = 0
    try:
        require(a.observer_growth_root is None or a.operation == 'render',
                '--observer-growth-root applies only to saved-state rendering')
        if a.chemistry_record is not None:
            require(a.operation in ('inspect', 'render'), 'saved chemistry supports inspect and render')
            require(not any((a.preset, a.descriptor, a.store, a.participants, a.renderer,
                             a.expected_head is not None, a.request_id, a.revision is not None,
                             a.time_ticks is not None, a.observer_growth_root)) and
                    a.region == 'sr_block/x_minus', 'chemistry observation selects its saved endpoint')
            require((a.output is not None) == (a.operation == 'render'),
                    'chemistry render needs a fresh --output directory')
            from scene_runtime import chemistry_observation
            result['inspection'] = chemistry_observation.inspect(a.chemistry_record)
            if a.operation == 'render':
                result['render'] = chemistry_observation.render(a.chemistry_record, a.output, result['inspection'])
        elif a.preset is not None:
            require(a.operation == 'create', '--preset requires --operation create')
            require(not any((a.descriptor, a.store, a.participants)),
                    'choose a preset or checkpoint-import inputs')
            require(a.region == 'sr_block/x_minus', 'heat preset supports only sr_block/x_minus')
            require(all(value is None for value in
                        (a.revision, a.time_ticks, a.expected_head, a.request_id, a.renderer, a.output)),
                    'preset creation accepts only a fresh project and optional response')
            from scene_runtime.heat_preset import create
            result['inspection'] = create(a.project)
        elif a.operation == 'create':
            require(all((a.descriptor,a.store,a.participants)), 'create needs descriptor, store, participant map')
            result['inspection'] = project.create(a.project,a.descriptor,a.store,a.participants)
        elif a.operation == 'inspect':
            result['inspection'] = project.inspect(a.project,a.revision,a.region,a.time_ticks)
        elif a.operation == 'resume':
            result = project.resume(a.project,a.expected_head,a.request_id)
        elif a.operation == 'save':
            require(a.output is not None, 'save needs fresh output directory')
            result['inspection'] = project.save(a.project,a.output)
        else:
            from scene_runtime.project_render import render
            require(a.output is not None and a.renderer is not None and a.revision is not None,
                    'render needs accepted revision, fresh output and renderer')
            result['render'] = render(a.project,a.revision,a.output,a.renderer,observer_growth_root=a.observer_growth_root)
            result['inspection'] = project.inspect(a.project,a.revision,a.region)
        result['status'] = 'passed'
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,sqlite3.Error,subprocess.TimeoutExpired) as error:
        result = dict(status='refused',error=str(error));code = 1
    if a.response: write(a.response,result)
    else: print(json.dumps(result,sort_keys=True,allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
