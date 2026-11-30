"""Entry point: `python -u -m email_sorter.bridge_server`."""

import sys

from email_sorter.bridge_server import com
from email_sorter.bridge_server.server import serve

serve(sys.stdin, sys.stdout, attach=com.attach, com_error=com.com_error)
