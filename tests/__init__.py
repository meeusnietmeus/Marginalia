import gc

# As in the app (see app.py): garbage is not collected on whichever thread happens to be busy, or a
# search thread could clean up the window of an earlier test, and Qt crashes. A run is short enough to
# do without collecting at all.
gc.disable()
