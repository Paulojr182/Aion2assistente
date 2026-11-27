import struct,unittest
import ctypes,threading
from aion.native_memory import compare_image_headers,ProcessReadError
from aion.native_memory import ReadOnlyProcess


class HeaderTests(unittest.TestCase):
    def fixture(self,raw_size=0):
        data=bytearray(1024);data[:2]=b'MZ'
        struct.pack_into('<I',data,60,128);data[128:132]=b'PE\0\0'
        struct.pack_into('<H',data,134,1)
        struct.pack_into('<H',data,148,240)
        struct.pack_into('<I',data,212,1024)
        struct.pack_into('<I',data,408,raw_size)
        struct.pack_into('<I',data,412,0x123400)
        return data

    def test_identical_headers(self):
        disk=self.fixture()
        self.assertEqual(compare_image_headers(disk,disk),[])

    def test_empty_section_raw_pointer_only_can_zero(self):
        disk=self.fixture();memory=bytearray(disk);memory[412:416]=bytes(4)
        self.assertEqual(len(compare_image_headers(memory,disk)),1)

    def test_nonempty_raw_section_change_is_rejected(self):
        disk=self.fixture(raw_size=512);memory=bytearray(disk);memory[412:416]=bytes(4)
        with self.assertRaises(ProcessReadError):compare_image_headers(memory,disk)

    def test_section_rva_change_is_rejected(self):
        disk=self.fixture();memory=bytearray(disk);memory[404]^=1
        with self.assertRaises(ProcessReadError):compare_image_headers(memory,disk)

    def test_header_identity_change_is_rejected(self):
        disk=self.fixture();memory=bytearray(disk);memory[136]^=1
        with self.assertRaises(ProcessReadError):compare_image_headers(memory,disk)


class FakeKernel:
    def __init__(self):
        self.pid=42;self.closed=[];self.partial=False;self.calls=0

    def GetProcessId(self,handle):return self.pid

    def CloseHandle(self,handle):self.closed.append(handle);return True

    def ReadProcessMemory(self,handle,address,buffer,size,count):
        self.calls+=1
        ctypes.memmove(buffer,b'x'*size,size)
        count._obj.value=size-1 if self.partial else size
        return True


class ReadBudgetTests(unittest.TestCase):
    def setUp(self):
        self.process=ReadOnlyProcess.__new__(ReadOnlyProcess)
        self.process.pid=42;self.process.handle=1;self.process.limit=8;self.process.used=0
        self.process.lock=threading.RLock();self.process.kernel=FakeKernel()

    def test_exact_read(self):
        self.assertEqual(self.process.read(0x10000,4),b'xxxx')
        self.assertEqual(self.process.used,4)

    def test_budget_rejects_before_native_call(self):
        with self.assertRaises(ProcessReadError):self.process.read(0x10000,9)
        self.assertEqual(self.process.kernel.calls,0)

    def test_partial_read_is_never_returned(self):
        self.process.kernel.partial=True
        with self.assertRaises(ProcessReadError):self.process.read(0x10000,4)

    def test_close_is_idempotent_and_prevents_reads(self):
        self.process.close();self.process.close()
        self.assertEqual(self.process.kernel.closed,[1])
        with self.assertRaises(ProcessReadError):self.process.read(0x10000,4)

    def test_invalid_address_never_reaches_native_reader(self):
        with self.assertRaises(ValueError):self.process.read(0,4)
        self.assertEqual(self.process.kernel.calls,0)
