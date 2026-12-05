import os
import sys

if not __package__:  # run as a file (plugin/hook installs): make `import exitproof` work
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exitproof import main

sys.exit(main())
