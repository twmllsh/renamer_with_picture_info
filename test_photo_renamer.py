import os
import tempfile
import unittest
from photo_renamer import get_decimal_from_dms, extract_dong_or_ri, compute_file_hash, strip_lot_number

class TestPhotoRenamerHelpers(unittest.TestCase):
    def test_get_decimal_from_dms_positive(self):
        # 37° 30' 30" N
        dms = [37, 30, 30]
        ref = 'N'
        expected = 37.50833333333333
        result = get_decimal_from_dms(dms, ref)
        self.assertAlmostEqual(result, expected, places=5)

    def test_get_decimal_from_dms_negative(self):
        # 127° 1' 30" W
        dms = [127, 1, 30]
        ref = 'W'
        expected = -127.025
        result = get_decimal_from_dms(dms, ref)
        self.assertAlmostEqual(result, expected, places=5)

    def test_get_decimal_from_dms_invalid(self):
        result = get_decimal_from_dms(None, 'N')
        self.assertEqual(result, 0.0)
        
        result = get_decimal_from_dms("invalid", 'N')
        self.assertEqual(result, 0.0)

    def test_extract_dong_or_ri_suburb(self):
        address = {'suburb': 'Yeoksam-dong', 'city': 'Seoul'}
        self.assertEqual(extract_dong_or_ri(address), 'Yeoksam-dong')

    def test_extract_dong_or_ri_unknown(self):
        address = {'country': 'South Korea'}
        self.assertEqual(extract_dong_or_ri(address), '알수없는지역')

    def test_extract_dong_or_ri_strips_lot_number(self):
        address = {'village': '중리 388번지'}
        self.assertEqual(extract_dong_or_ri(address), '중리')

    def test_strip_lot_number_plain(self):
        self.assertEqual(strip_lot_number('철원읍 454번지'), '철원읍')

    def test_strip_lot_number_with_mountain_prefix(self):
        self.assertEqual(strip_lot_number('관전리 산12-3번지'), '관전리')

    def test_strip_lot_number_no_lot_number(self):
        self.assertEqual(strip_lot_number('역삼동'), '역삼동')

    def test_strip_lot_number_only_lot_number_keeps_original(self):
        self.assertEqual(strip_lot_number('388번지'), '388번지')

    def test_compute_file_hash_identical_content_same_hash(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path_a = os.path.join(tmp_dir, 'a.jpg')
            path_b = os.path.join(tmp_dir, 'b.jpg')
            with open(path_a, 'wb') as f:
                f.write(b'same-bytes')
            with open(path_b, 'wb') as f:
                f.write(b'same-bytes')

            self.assertEqual(compute_file_hash(path_a), compute_file_hash(path_b))

    def test_compute_file_hash_different_content_different_hash(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path_a = os.path.join(tmp_dir, 'a.jpg')
            path_b = os.path.join(tmp_dir, 'b.jpg')
            with open(path_a, 'wb') as f:
                f.write(b'bytes-one')
            with open(path_b, 'wb') as f:
                f.write(b'bytes-two')

            self.assertNotEqual(compute_file_hash(path_a), compute_file_hash(path_b))

if __name__ == '__main__':
    unittest.main()
