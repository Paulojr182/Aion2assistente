"""Bounded local IPC test, without opening the game or an elevated process."""
import subprocess,sys
code="""import faulthandler,unittest
faulthandler.dump_traceback_later(5)
suite=unittest.defaultTestLoader.discover('tests',pattern='test_local_pipe.py')
result=unittest.TextTestRunner(verbosity=2).run(suite)
sys_exit=0 if result.wasSuccessful() else 1
raise SystemExit(sys_exit)
"""
try:
    result=subprocess.run([sys.executable,'-u','-X','utf8','-B','-c',code],timeout=9)
    raise SystemExit(result.returncode)
except subprocess.TimeoutExpired:
    print('IPC test timed out; its own child test process was terminated.')
    raise SystemExit(1)
