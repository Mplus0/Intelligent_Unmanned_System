"""Small fixtures cover PCD layouts that the task sheet's crop example cannot read."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pcd_tools import prepare, read_xyz


class PCDTests(unittest.TestCase):
    def test_reordered_ascii_counts_nan_crop_centroid(self):
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / 'in.pcd', Path(directory) / 'out.pcd'
            source.write_text('FIELDS intensity z normal x y\nSIZE 4 4 4 4 4\n'
                              'TYPE F F F F F\nCOUNT 1 1 3 1 1\nWIDTH 4\nHEIGHT 1\nPOINTS 4\nDATA ascii\n'
                              '9 0.01 1 2 3 0.01 0.01\n8 0.03 1 2 3 0.03 0.03\n'
                              '7 2 1 2 3 2 2\n6 nan 1 2 3 0 0\n')
            metadata = prepare(source, output, .1, [-1, 1, -1, 1, -1, 1])
            self.assertEqual((metadata['source_points'], metadata['finite_points'],
                              metadata['cropped_points'], metadata['output_points']), (4, 3, 2, 1))
            np.testing.assert_allclose(read_xyz(output), [[.02, .02, .02]])

    def test_binary_mixed_types_and_field_order(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'in.pcd'
            header = ('FIELDS ring y x z\nSIZE 2 8 4 4\nTYPE U F F F\nCOUNT 1 1 1 1\n'
                      'WIDTH 2\nHEIGHT 1\nPOINTS 2\nDATA binary\n')
            data = np.array([(4, 2., 1., 3.), (5, -2., -1., -3.)],
                            dtype=[('ring', '<u2'), ('y', '<f8'), ('x', '<f4'), ('z', '<f4')])
            source.write_bytes(header.encode() + data.tobytes())
            np.testing.assert_array_equal(read_xyz(source), [[1, 2, 3], [-1, -2, -3]])
            source.write_bytes(header.encode() + data.tobytes()[:-1])
            with self.assertRaises(ValueError):
                read_xyz(source)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            prepare('unused', 'unused', float('nan'))


if __name__ == '__main__':
    unittest.main()
