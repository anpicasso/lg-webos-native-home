"""Run the production loop against a virtual, in-memory source/sink, not user devices."""
import os
import stat
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import call, patch, Mock
from test_worker import w, ENTRY, HERE, policy


class RuntimeTest(unittest.TestCase):
    def test_isolated_offline_entrypoint_and_bad_args(self):
        base=[sys.executable,'-I','-B',str(ENTRY)]
        check=subprocess.run(base+['--check'],capture_output=True,text=True,timeout=5)
        self.assertEqual(check.returncode,0,check.stderr); self.assertIn('offline',check.stdout)
        bad=subprocess.run(base+['--device','/dev/input/event1'],capture_output=True,timeout=5)
        self.assertNotEqual(bad.returncode,0)

    def test_open_rejects_wrong_type_before_open_and_replacement_after_open(self):
        node=SimpleNamespace(st_mode=stat.S_IFCHR,st_rdev=223)
        with patch.object(w.os,'lstat',return_value=SimpleNamespace(st_mode=stat.S_IFREG)) as before,patch.object(w.os,'open') as op:
            with self.assertRaises(OSError): w.open_node('/dev/uinput',os.O_WRONLY,(10,223))
            op.assert_not_called()
        with patch.object(w.os,'lstat',return_value=node),patch.object(w.os,'fstat',return_value=SimpleNamespace(st_mode=stat.S_IFREG)),patch.object(w.os,'major',return_value=10,create=True),patch.object(w.os,'minor',return_value=223,create=True),patch.object(w.os,'O_CLOEXEC',1<<20,create=True),patch.object(w.os,'O_NOFOLLOW',1<<21,create=True),patch.object(w.os,'O_NONBLOCK',1<<22,create=True),patch.object(w.os,'open',return_value=9) as op,patch.object(w.os,'close') as close:
            with self.assertRaises(OSError): w.open_node('/dev/uinput',os.O_WRONLY,(10,223))
            op.assert_called_once_with('/dev/uinput',os.O_WRONLY|1<<20|1<<21|1<<22); close.assert_called_once_with(9)

    def test_hotplug_uses_new_node_closes_old_no_grab_no_old_key(self):
        self.assertTrue(hasattr(w,'one_session'),'hotplug loop missing')
        clock=[1.0]; polls=[]; outputs=[]; created=[]
        class Output:
            def __init__(self): created.append(self); self.closed=False
            def tap(self,a): outputs.append(a)
            def close(self):self.closed=True
        state={'app':'test.home','excluded':[]}
        def bus(uri):
            if uri==w.POWER:return dict(returnValue=True,state='Active')
            if uri==w.POLICY:return policy(excluded=state['excluded'])
            return dict(returnValue=True,appId=state['app'])
        real_pump=w.pump
        def stream(fd, held, hats, output):
            batch=[(1,305,1),(1,305,0),(1,306,1)] if fd==5 else [(1,306,0),(1,305,1)]
            frames=[]
            def read(fd,n):
                if not batch:return b''
                clock[0]+=1
                edge=batch.pop(0)
                if fd==5 and edge[-1]==0:state.update(app='test.game',excluded=['test.game'])
                if fd==6:state.update(app='test.home',excluded=[])
                return w.EVENT.pack(int(clock[0]),0,*edge)+w.EVENT.pack(int(clock[0]),0,0,0,0)
            pf=Mock();pf.poll.return_value=[(fd,1)]
            with patch.object(w,'boot_clock',side_effect=lambda:clock[0]),patch.object(w,'make_poll',return_value=pf),patch.object(w.os,'read',side_effect=read),patch.object(w,'luna',side_effect=bus):
                real_pump(fd,held,hats,output)
                polls.append(pf.poll.call_args_list)
        with patch.object(w,'candidates',side_effect=[[],[('/dev/input/event13',(13,77))],[('/dev/input/event31',(13,95))]]),patch.object(w,'open_node',side_effect=[5,6]) as op,patch.object(w,'snapshot',side_effect=[(set(),{16:0,17:0}),({306},{16:0,17:0})]),patch.object(w,'Keyboard',Output),patch.object(w,'pump',side_effect=stream),patch.object(w.os,'close') as close:
            for _ in range(3): w.one_session()
            self.assertEqual(outputs,['OK','OK']);self.assertTrue(all(x.closed for x in created))
            self.assertEqual(close.call_args_list,[call(5),call(6)]);self.assertEqual(len(polls),2)
            self.assertEqual(op.call_args_list,[call('/dev/input/event13',os.O_RDONLY,(13,77)),call('/dev/input/event31',os.O_RDONLY,(13,95))])

    def test_absent_or_ambiguous_device_no_output_no_ls2(self):
        self.assertTrue(hasattr(w,'one_session'))
        with patch.object(w,'candidates',return_value=[('a',(13,1)),('b',(13,2))]),patch.object(w,'open_node') as op,patch.object(w,'luna') as read:
            w.one_session();op.assert_not_called();read.assert_not_called()

    def test_syn_dropped_resyncs_in_place_before_accepting_new_edges(self):
        clock=[0.0]
        # Lost sync, missing release, then an old press after SYN_REPORT in the same read.
        batches=[[(1,305,1),(0,3,0)],[(1,304,1),(0,0,0),(1,306,1),(0,0,0)],
                 [(1,305,1),(0,0,0)],[(1,305,0),(0,0,0)],[(1,305,1),(0,0,0)]]
        def read(fd,n):
            if not batches:return b''
            clock[0]+=1
            return b''.join(w.EVENT.pack(int(clock[0]),0,*edge) for edge in batches.pop(0))
        pf=Mock();pf.poll.return_value=[(4,1)]; kb=Mock()
        with patch.object(w,'make_poll',return_value=pf),patch.object(w.os,'read',side_effect=read),patch.object(w,'boot_clock',side_effect=lambda:clock[0]),patch.object(w,'snapshot',return_value=({305},{16:0,17:0})) as resync,patch.object(w,'authorize',return_value='OK') as decide:
            w.pump(4,set(),{16:0,17:0},kb)
            resync.assert_called_once_with(4);decide.assert_called_once_with(w.luna,(1,305,1));kb.tap.assert_called_once_with('OK')
