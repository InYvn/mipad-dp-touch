"""TouchCanvas — a native note window backed by the tablet pen and touch.

The host imports this package once per process (PyObjC classes cannot be
redefined), so ``create`` must stay a thin factory.
"""

VERSION = '0.1.0'
PLUGIN_ID = 'touchcanvas'

__all__ = ['VERSION', 'PLUGIN_ID', 'create']


def create(on_hide=None, log=None):
    from .window import TouchController
    return TouchController(on_hide=on_hide, log=log)
