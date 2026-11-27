import os,threading,unittest,uuid,ctypes
from aion.local_pipe import PipeAPI


@unittest.skipUnless(os.name=='nt','Windows local IPC integration')
class LocalPipeTests(unittest.TestCase):
    def test_current_user_request_response(self):
        api=PipeAPI();name='AionRebuildReadOnly-'+uuid.uuid4().hex
        server=api.server(name);errors=[];client=None
        def serve():
            try:
                if not api.accept(server,timeout=2):raise TimeoutError('No local client')
                request=api.receive(server,1024)
                api.send(server,b'ack:'+request)
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=serve,daemon=True);thread.start()
        try:
            client=api.connect_client(name)
            api.send(client,b'read-only-test')
            self.assertEqual(api.receive(client,1024),b'ack:read-only-test')
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[])
        finally:
            if client:api.k.CloseHandle(client)
            api.k.CloseHandle(server)

    def test_two_sequential_requests_wait_for_ack_before_disconnect(self):
        api=PipeAPI();name='AionRebuildReadOnly-'+uuid.uuid4().hex
        server=api.server(name);errors=[]
        def serve():
            try:
                for _ in range(2):
                    if not api.accept(server,timeout=2):raise TimeoutError('No client')
                    message=api.receive(server,1024)
                    api.send(server,b'response:'+message)
                    if api.receive(server,16,timeout=2)!=b'ACK':raise ValueError('No ACK')
                    api.k.DisconnectNamedPipe(server)
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=serve,daemon=True);thread.start()
        try:
            for message in (b'first',b'second'):
                client=api.connect_client(name)
                try:
                    api.send(client,message)
                    self.assertEqual(api.receive(client,1024),b'response:'+message)
                    api.send(client,b'ACK')
                finally:api.k.CloseHandle(client)
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
        finally:api.k.CloseHandle(server)
