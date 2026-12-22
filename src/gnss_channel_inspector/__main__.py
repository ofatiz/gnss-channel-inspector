from gnss_channel_inspector.main import main

# Guarded: worker processes (spawned) re-import the main module and must not
# start another window.
if __name__ == "__main__":
    raise SystemExit(main())
