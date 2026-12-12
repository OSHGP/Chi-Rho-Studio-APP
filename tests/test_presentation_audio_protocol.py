import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "chi_rho_studio"))
import shutil
import socket
import struct
import subprocess
import tempfile
from pathlib import Path
import unittest
from audio_protocol import HEADER, Parser, ProtocolError, MAX_BUFFER


def packet(kind=2, sequence=1, generation=1, payload=struct.pack('<ff',0.25,-0.5)):
    if kind != 2: payload=b''
    return HEADER.pack(b'CRSA',1,kind,48000,2,len(payload)//8,len(payload),generation,0,
                       sequence,1234567,0)+payload


class ProtocolTests(unittest.TestCase):
    def test_every_byte_fragment_and_interleaved_channels(self):
        parser=Parser();result=[]
        for value in packet(): result.extend(parser.feed(bytes([value])))
        self.assertEqual(len(result),1)
        self.assertEqual(struct.unpack('<ff',result[0]['payload']),(0.25,-0.5))

    def test_start_pcm_stop_and_sequence_gap(self):
        result=Parser().feed(packet(1,1)+packet(2,3)+packet(3,4))
        self.assertEqual([p['kind'] for p in result],[1,2,3])
        self.assertTrue(result[1]['gap'])

    def test_malformed_format_size_and_sequence(self):
        valid=packet()
        for offset,value in ((4,9),(8,44100),(12,1),(16,0),(20,999999),(24,0),(28,1)):
            broken=bytearray(valid)
            struct.pack_into('<H' if offset==4 else '<I',broken,offset,value)
            with self.assertRaises(ProtocolError): Parser().feed(broken)
        parser=Parser();parser.feed(valid)
        with self.assertRaises(ProtocolError): parser.feed(valid)

    def test_buffer_is_bounded(self):
        with self.assertRaises(ProtocolError): Parser().feed(b'X'*(MAX_BUFFER+1))

    @unittest.skipUnless(shutil.which('g++'), 'g++ required for native transport test')
    def test_compiled_cpp_transport_over_real_loopback_socket(self):
        root=Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temp, socket.socket() as server:
            binary=Path(temp)/'transport-test'
            subprocess.run(['g++','-std=c++20','-Wall','-Wextra','-Werror','-pthread',
                            '-fno-exceptions','-fno-rtti',
                            str(root/'test_presentation_pcm_transport.cpp'),'-o',str(binary)],check=True)
            server.bind(('127.0.0.1',0));server.listen(1);server.settimeout(5)
            token=b'0123456789abcdef0123456789abcdef'
            process=subprocess.Popen([str(binary),str(server.getsockname()[1]),token.decode()],
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                connection,_=server.accept()
                with connection:
                    connection.settimeout(5);data=b''
                    while len(data)<32: data+=connection.recv(32-len(data))
                    self.assertEqual(data,token)
                    parser=Parser();packets=[]
                    while len(packets)<3:
                        chunk=connection.recv(7)
                        self.assertTrue(chunk)
                        packets.extend(parser.feed(chunk))
                stdout,stderr=process.communicate(b'\n',timeout=5)
                self.assertEqual(process.returncode,0,stderr.decode())
                self.assertEqual([p['kind'] for p in packets],[1,2,3])
                self.assertEqual(struct.unpack('<ffff',packets[1]['payload']),(0.25,-0.5,0.5,-0.25))
                self.assertIn(b'CAPTURE_CONNECTED',stdout)
            finally:
                if process.poll() is None:
                    process.kill();process.communicate()


if __name__=='__main__': unittest.main()
