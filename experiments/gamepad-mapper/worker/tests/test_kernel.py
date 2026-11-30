"""Linux UAPI boundary tests, synthetic descriptors and fake kernel responses only."""
import os
import stat
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch, call
from test_worker import w


class KernelTest(unittest.TestCase):
    def test_discovery_exact_identity_dynamic_number(self):
        self.assertTrue(hasattr(w,'candidates'),'discovery missing')
        attrs={'id/bustype':'0005','id/vendor':'054c','id/product':'0ce6','name':'DualSense Wireless Controller'}
        nodes={'event27':attrs,'event31':dict(attrs,name='DualSense Wireless Controller Touchpad'),
               'event5':dict(attrs,name='LGE RCU'),'event3':dict(attrs,**{'id/bustype':'0003'}),
               'event9':dict(attrs,**{'id/product':'0ce7'}),'event14':dict(attrs,**{'id/vendor':'1234'})}
        def attr(path):
            node,key=path.split('/sys/class/input/')[1].split('/',1)
            if node=='event7': raise FileNotFoundError()
            return '13:91' if key=='dev' else nodes[node][key.split('device/')[1]]
        with patch.object(w.os,'listdir',return_value=list(nodes)+['event../1','mouse0','event7']),patch.object(w,'attr',side_effect=attr):
            self.assertEqual(list(w.candidates()),[('/dev/input/event27',(13,91))])

    def test_fd_identity_capabilities_clock_and_initial_state(self):
        self.assertTrue(hasattr(w,'snapshot'),'snapshot missing')
        def bits(*on,length): return sum(1<<n for n in on).to_bytes(length,'little')
        replies={2:struct.pack('=4H',5,0x54c,0xce6,55),6:b'DualSense Wireless Controller\0',
                 0x21:bits(305,306,length=96),0x23:bits(16,17,length=8),0x18:bits(305,length=96),
                 0x50:struct.pack('=6i',-1,-1,1,0,0,0),0x51:struct.pack('=6i',0,-1,1,0,0,0)}
        def fetch(fd,nr,size): return replies[nr].ljust(size,b'\0')
        with patch.object(w,'evget',side_effect=fetch),patch.object(w,'control') as ioctl:
            self.assertEqual(w.snapshot(7),({305},{16:-1,17:0}))
            self.assertIn(call(7,0x400445a0,struct.pack('=i',7)),ioctl.call_args_list)
            for nr,value in [(2,struct.pack('=4H',3,0x54c,0xce6,1)),(6,b'LGE RCU\0'),(0x21,bytes(96)),
                             (0x23,bytes(8)),(0x50,struct.pack('=6i',0,0,255,0,0,0))]:
                with self.subTest(nr=nr),patch.dict(replies,{nr:value}),self.assertRaises(OSError): w.snapshot(7)

    def test_output_only_allowlisted_codes_paired_in_single_write(self):
        self.assertTrue(hasattr(w,'Keyboard'),'uinput missing')
        with patch.object(w,'open_node',return_value=109) as op,patch.object(w,'control') as ioctl,patch.object(w.os,'close') as close,patch.object(w.os,'write',side_effect=lambda fd,b:len(b)) as output:
            kb=w.Keyboard(); op.assert_called_once_with('/dev/uinput',os.O_WRONLY,(10,223))
            calls=ioctl.call_args_list
            self.assertEqual(calls[0],call(109,0x40045564,1))
            self.assertEqual([c.args[2] for c in calls if c.args[1]==0x40045565],sorted(set(w.CODES.values())))
            self.assertEqual(calls[-1],call(109,0x5501,0)); self.assertEqual(calls[-2].args[1],0x405c5503)
            self.assertEqual(struct.unpack('=4H80sI',calls[-2].args[2])[0],6)
            kb.tap('BACK');fd,payload=output.call_args.args
            self.assertEqual(fd,109); self.assertEqual([x[2:] for x in w.EVENT.iter_unpack(payload)],[(1,412,1),(0,0,0),(1,412,0),(0,0,0)])
            with self.assertRaises(ValueError): kb.tap('POWER')
            output.return_value=1;output.side_effect=None
            with self.assertRaises(OSError): kb.tap('OK')
            kb.close(); self.assertEqual(ioctl.call_args_list[-1],call(109,0x5502,0)); close.assert_called_once_with(109)

    def test_failed_keyboard_setup_closes_not_reused(self):
        self.assertTrue(hasattr(w,'Keyboard'))
        with patch.object(w,'open_node',return_value=86),patch.object(w,'control',side_effect=OSError()),patch.object(w.os,'close') as close:
            with self.assertRaises(OSError): w.Keyboard()
            close.assert_called_once_with(86)

    def test_input_candidate_advances_source_not_video_output_mode(self):
        self.assertEqual(w.CODES['INPUT'],241)  # Linux KEY_VIDEO_NEXT, TV interpretation unverified.

    def test_evget_requests_read_only_ioctl_and_keeps_mutated_bytes(self):
        fake=Mock()
        def ioctl(fd,req,data):data[:]=b'x'*len(data);return len(data)
        fake.ioctl.side_effect=ioctl
        self.assertTrue(hasattr(w,'fcntl'), 'Linux dependency not checked at isolated import')
        with patch.object(w,'fcntl',fake):self.assertEqual(w.evget(44,2,8),b'x'*8)
        self.assertEqual(fake.ioctl.call_args.args[:2],(44,0x80084502))
