# dmgbuild settings for Cicada's DMG (scripts/release/make-dmg.sh; G182). dmgbuild runs this file with `defines`
# (the -D values) in scope. The window: Cicada on the left, the Applications link on the right, over
# background.png (and its @2x sibling, which dmgbuild combines into one HiDPI picture). The icon centres, icon_size and
# text_size must stay as make_background.py draws for: it paints the white names just above Finder's own black ones.
import os.path

application = defines["app"]  # noqa: F821  (given by make-dmg.sh)
appname = os.path.basename(application)
here = defines["here"]  # noqa: F821

format = "ULFO"            # lzfse; macOS 10.11 or later, and Cicada needs 14
files = [application]
symlinks = {"Applications": "/Applications"}

background = os.path.join(here, "background.png")
window_rect = ((200, 120), (660, 432))   # the frame: 400 points of picture under a 32-point title bar
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
show_icon_preview = False
include_icon_view_settings = True
include_list_view_settings = False

icon_size = 128
text_size = 10             # the smallest Finder allows: its own names, black on near-black, are not meant to show
label_pos = "bottom"
arrange_by = None
icon_locations = {appname: (165, 184), "Applications": (495, 184)}
