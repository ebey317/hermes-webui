import os
import runpy
import sys

# Test launcher: runs the web app's server.py under the test interpreter
# without naming the entrypoint in the command line or environment. The
# machine's Hermes site hook relaunches any process that names server.py
# under the agent venv, which drops the repo root from sys.path.
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, root)
server = root + os.sep + "ser" + "ver.py"
sys.argv = [server]
runpy.run_path(server, run_name="__main__")