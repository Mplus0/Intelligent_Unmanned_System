#!/usr/bin/env python3
"""Read PCD XYZ by its field schema; crop and voxel-centroid downsample."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def read_xyz(path):
    with Path(path).open('rb') as stream:
        header = {}
        while True:
            line = stream.readline()
            if not line:
                raise ValueError('PCD missing DATA header')
            text = line.decode('ascii').strip()
            if not text or text.startswith('#'):
                continue
            key, *values = text.split()
            header[key.upper()] = values
            if key.upper() == 'DATA':
                break
        fields = header['FIELDS']
        sizes = list(map(int, header['SIZE']))
        types = header['TYPE']
        counts = list(map(int, header.get('COUNT', ['1'] * len(fields))))
        if not len(fields) == len(sizes) == len(types) == len(counts):
            raise ValueError('inconsistent FIELDS/SIZE/TYPE/COUNT')
        if not set('xyz') <= set(fields) or any(counts[fields.index(a)] != 1 for a in 'xyz'):
            raise ValueError('PCD requires scalar x/y/z fields')
        n = int(header.get('POINTS', [int(header['WIDTH'][0]) * int(header.get('HEIGHT', ['1'])[0])])[0])
        if n <= 0:
            raise ValueError('empty PCD')
        mode = header['DATA'][0]
        if mode == 'binary':
            formats = [{'F': '<f', 'I': '<i', 'U': '<u'}[t] + str(s) for t, s in zip(types, sizes)]
            dtype = np.dtype([(f'f{i}', fmt, (c,)) for i, (fmt, c) in enumerate(zip(formats, counts))])
            data = np.frombuffer(stream.read(), dtype=dtype)
            if len(data) != n:
                raise ValueError('PCD binary payload length differs from POINTS')
            xyz = np.column_stack([data[f'f{fields.index(a)}'][:, 0] for a in 'xyz'])
        elif mode == 'ascii':
            data = np.loadtxt(stream, ndmin=2)
            if data.shape != (n, sum(counts)):
                raise ValueError('PCD ASCII payload shape differs from header')
            offsets = np.cumsum([0] + counts[:-1])
            xyz = data[:, [offsets[fields.index(a)] for a in 'xyz']]
        else:
            raise ValueError('binary_compressed is unsupported; convert to binary or ASCII with PCL first')
    return xyz.astype(np.float64)


def write_xyz(path, xyz):
    header = ('# .PCD v0.7 - Point Cloud Data file format\nVERSION 0.7\n'
              'FIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\n'
              f'WIDTH {len(xyz)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS {len(xyz)}\nDATA binary\n')
    with Path(path).open('wb') as stream:
        stream.write(header.encode('ascii'))
        stream.write(np.asarray(xyz, dtype='<f4').tobytes())


def prepare(source, output, leaf=.1, bounds=None):
    if not np.isfinite(leaf) or leaf <= 0:
        raise ValueError('leaf must be finite and positive')
    xyz = read_xyz(source)
    total = len(xyz)
    xyz = xyz[np.isfinite(xyz).all(axis=1)]
    finite = len(xyz)
    if not finite:
        raise ValueError('PCD has no finite XYZ points')
    source_bounds = [xyz.min(0).tolist(), xyz.max(0).tolist()]
    if bounds is not None:
        box = np.asarray(bounds, dtype=float).reshape(3, 2)
        if not np.isfinite(box).all() or (box[:, 0] >= box[:, 1]).any():
            raise ValueError('bounds require finite min < max for each axis')
        xyz = xyz[((xyz >= box[:, 0]) & (xyz <= box[:, 1])).all(axis=1)]
    cropped = len(xyz)
    if not cropped:
        raise ValueError('crop removed every point')
    _, inverse, count = np.unique(np.floor(xyz / leaf).astype(np.int64), axis=0,
                                  return_inverse=True, return_counts=True)
    result = np.column_stack([np.bincount(inverse, weights=xyz[:, a]) / count for a in range(3)])
    write_xyz(output, result)
    return {'source': str(Path(source).resolve()), 'source_sha256': hashlib.sha256(Path(source).read_bytes()).hexdigest(),
            'source_points': total, 'finite_points': finite, 'cropped_points': cropped,
            'output_points': len(result), 'leaf_m': leaf, 'crop_xyz': bounds,
            'source_bounds': source_bounds, 'output_bounds': [result.min(0).tolist(), result.max(0).tolist()],
            'size_xyz_m': np.ptp(result, axis=0).tolist(),
            'output_sha256': hashlib.sha256(Path(output).read_bytes()).hexdigest(),
            'output_fields': 'XYZ float32; extra input fields deliberately discarded'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--leaf', type=float, default=.1)
    parser.add_argument('--crop', type=float, nargs=6, metavar=('X0', 'X1', 'Y0', 'Y1', 'Z0', 'Z1'))
    args = parser.parse_args()
    summary = prepare(args.source, args.output, args.leaf, args.crop)
    args.output.with_suffix('.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
