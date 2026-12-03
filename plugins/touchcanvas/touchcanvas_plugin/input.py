"""UI-independent input policy for the TouchCanvas view.

AppKit delivers one pointer at a time (the stylus, the mouse or a trackpad
drag). Direct finger contacts arrive out of band from the host tablet reader,
so this class decides who owns the canvas:

* one contact  -> ink in finger mode, navigation otherwise
* two contacts -> pan/zoom, and any unfinished finger stroke is cancelled
* stylus       -> ink in pen mode only
* plain mouse  -> ink in mouse mode only

The view feeds it plain dictionaries, which keeps the policy testable without
a window or a graphics context.
"""

MODES = ('pen', 'finger', 'mouse')


class PointerArbiter:
    def __init__(self):
        self.finger_ink = False     # writing with a fingertip is opt-in
        self.reset()

    def reset(self):
        self.contacts = {}          # contact id -> (x, y) in view points
        self.finger_stroke = False  # a one-finger stroke is being drawn
        self.panning = False
        self.pinch = None           # (start_distance, start_zoom)
        self.space = False

    # ---------------------------------------------------------------- 触点
    def touch(self, contacts, mode):
        """Feed the current contact set.

        Returns a list of actions for the view: ``('cancel',)``, ``('ink', point)``
        or ``('navigate',)``. Contacts carry ids that stay stable for a gesture.
        """
        previous = self.contacts
        self.contacts = {cid: (x, y) for cid, x, y in contacts}
        actions = []
        if len(self.contacts) >= 2:
            if self.finger_stroke:
                self.finger_stroke = False
                actions.append(('cancel',))
            self.panning = True
            return actions
        if not self.contacts:
            if self.finger_stroke:
                self.finger_stroke = False
                actions.append(('end',))
            self.panning = False
            return actions
        # One contact left: finish a two-finger gesture before accepting ink.
        if len(previous) >= 2:
            self.panning = False
            return actions
        if mode == 'finger' and not self.panning:
            point = next(iter(self.contacts.values()))
            if self.finger_ink:
                self.finger_stroke = True
                actions.append(('ink', point))
            else:
                actions.append(('pan', point))       # one finger moves the page
        return actions

    def can_start_ink(self, mode, source):
        """``source`` is 'stylus', 'mouse' or 'finger'."""
        if mode == 'pen':
            return source == 'stylus'
        if mode == 'mouse':
            return source == 'mouse'
        return mode == 'finger' and source == 'finger' and self.finger_ink

    def can_navigate(self, mode, source):
        # The pointer may always pan/zoom; ink is what the mode restricts.
        return True

    def pan_allowed(self):
        return not self.finger_stroke
