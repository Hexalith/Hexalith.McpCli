"""Qualify the shared receipt reader on native Windows."""

import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import product_packages


@unittest.skipUnless(os.name == 'nt', 'Requires native Windows file handles.')
class WindowsProductReceiptTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.receipt = self.root / 'prépared.json'
        self.payload = b'{\r\n"ok": true\r\n}\r\n'
        self.receipt.write_bytes(self.payload)

    def assert_handle_closed(self, handle):
        get_handle_information = ctypes.WinDLL('kernel32', use_last_error=True).GetHandleInformation
        get_handle_information.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        get_handle_information.restype = wintypes.BOOL
        flags = wintypes.DWORD()
        self.assertFalse(get_handle_information(handle, ctypes.byref(flags)))
        self.assertEqual(6, ctypes.get_last_error())  # ERROR_INVALID_HANDLE

    def test_reads_exact_bytes_and_enforces_the_default_size_limit(self):
        self.assertEqual(
            ({'ok': True}, hashlib.sha256(self.payload).hexdigest()),
            product_packages.read_json_with_digest(self.receipt),
        )
        limit = product_packages.OUTPUT_LIMIT
        at_limit = self.payload.ljust(limit)
        self.receipt.write_bytes(at_limit)
        self.assertEqual(
            ({'ok': True}, hashlib.sha256(at_limit).hexdigest()),
            product_packages.read_json_with_digest(self.receipt),
        )
        self.receipt.write_bytes(at_limit + b' ')
        with self.assertRaisesRegex(ValueError, rf'^Evidence exceeds the size limit \({limit + 1} bytes\)\.$'):
            product_packages.read_json_with_digest(self.receipt)

    def test_refuses_a_static_file_symlink_before_reading(self):
        link = self.root / 'link.json'
        link.symlink_to(self.receipt)
        kernel = product_packages._windows_files
        with patch.object(kernel, 'GetFileInformationByHandleEx', wraps=kernel.GetFileInformationByHandleEx) as inspect, \
                patch.object(product_packages, 'read_capped') as read:
            with self.assertRaisesRegex(ValueError, r'^Evidence must be a regular file\.$'):
                product_packages.read_json_with_digest(link)
            inspect.assert_called_once()
            read.assert_not_called()
        self.assert_handle_closed(inspect.call_args.args[0])
        self.assertEqual(self.payload, self.receipt.read_bytes())

    def test_refuses_a_symlink_swapped_in_at_open(self):
        target = self.root / 'target.json'
        target.write_bytes(self.payload)
        link = self.root / 'link.json'
        link.symlink_to(target)
        original_open = open

        def swap_then_open(path, *args, **kwargs):
            self.assertEqual(self.receipt, path)
            self.assertFalse(path.is_symlink())
            os.replace(link, path)
            return original_open(path, *args, **kwargs)

        with patch.object(product_packages, 'open', create=True, side_effect=swap_then_open) as opener, \
                patch.object(product_packages, 'read_capped', wraps=product_packages.read_capped) as read:
            with self.assertRaisesRegex(ValueError, r'^Evidence must be a regular file\.$'):
                product_packages.read_json_with_digest(self.receipt)
            opener.assert_called_once()
            read.assert_not_called()
        self.assertTrue(self.receipt.is_symlink())
        self.assertEqual(self.payload, target.read_bytes())

    def test_checks_and_reads_the_handle_if_the_leaf_is_replaced_after_open(self):
        target = self.root / 'target.json'
        target.write_bytes(b'{"changed": true}')
        link = self.root / 'link.json'
        link.symlink_to(target)
        displaced = self.root / 'original.json'
        kernel = product_packages._windows_files
        read_attributes = kernel.GetFileInformationByHandleEx

        def swap_then_read_attributes(*args):
            self.receipt.rename(displaced)
            link.rename(self.receipt)
            return read_attributes(*args)

        with patch.object(kernel, 'GetFileInformationByHandleEx', side_effect=swap_then_read_attributes) as inspect:
            self.assertEqual(
                ({'ok': True}, hashlib.sha256(self.payload).hexdigest()),
                product_packages.read_json_with_digest(self.receipt),
            )
            inspect.assert_called_once()
        self.assertTrue(self.receipt.is_symlink())
        self.assertEqual(self.payload, displaced.read_bytes())
        self.assertEqual(b'{"changed": true}', target.read_bytes())

    def test_refuses_missing_directory_and_device_leaves(self):
        import msvcrt

        kernel = product_packages._windows_files
        for path in (self.root / 'missing.json', self.root, self.root / 'NUL'):
            with self.subTest(path=path.name), \
                    patch.object(kernel, 'GetFileInformationByHandleEx',
                                 wraps=kernel.GetFileInformationByHandleEx) as inspect, \
                    patch.object(msvcrt, 'open_osfhandle', wraps=msvcrt.open_osfhandle) as transfer, \
                    patch.object(product_packages, 'read_capped') as read:
                with self.assertRaisesRegex(ValueError, r'^Evidence must be a regular file\.$'):
                    product_packages.read_json_with_digest(path)
                if path == self.root:
                    inspect.assert_called_once()
                    self.assert_handle_closed(inspect.call_args.args[0])
                else:
                    inspect.assert_not_called()
                transfer.assert_not_called()
                read.assert_not_called()

    def test_successful_transfer_uses_a_noninheritable_descriptor_and_closes_it(self):
        import msvcrt

        read_capped = product_packages.read_capped
        handles = []

        def inspect_read(stream, limit):
            fd = stream.fileno()
            handles.append(msvcrt.get_osfhandle(fd))
            self.assertFalse(os.get_inheritable(fd))
            return read_capped(stream, limit)

        with patch.object(product_packages, 'read_capped', side_effect=inspect_read):
            self.assertEqual({'ok': True}, product_packages.read_json(self.receipt))
        handle, = handles
        self.assert_handle_closed(handle)

    def test_failed_transfer_closes_the_native_handle(self):
        import msvcrt

        with patch.object(msvcrt, 'open_osfhandle', side_effect=OSError('fixture transfer failure')) as transfer, \
                patch.object(product_packages, 'read_capped') as read:
            with self.assertRaisesRegex(OSError, r'^fixture transfer failure$'):
                product_packages.read_json_with_digest(self.receipt)
            transfer.assert_called_once()
            read.assert_not_called()
        self.assert_handle_closed(transfer.call_args.args[0])

    def test_failed_handle_inspection_closes_the_native_handle(self):
        import msvcrt

        def denied(*_args):
            self.receipt.rename(self.root / 'original.json')
            self.receipt.mkdir()
            ctypes.set_last_error(5)  # ERROR_ACCESS_DENIED
            return 0

        with patch.object(product_packages._windows_files, 'GetFileInformationByHandleEx', side_effect=denied) as inspect, \
                patch.object(msvcrt, 'open_osfhandle') as transfer, \
                patch.object(product_packages, 'read_capped') as read:
            with self.assertRaises(PermissionError) as failure:
                product_packages.read_json_with_digest(self.receipt)
            self.assertEqual(5, failure.exception.winerror)
            inspect.assert_called_once()
            transfer.assert_not_called()
            read.assert_not_called()
        self.assert_handle_closed(inspect.call_args.args[0])
