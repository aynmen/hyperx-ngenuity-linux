"""The command that pip installs. The setup file and Linux packages do not use it."""
import os
import sys

HELP = """hyperx-ngenuity-linux            open the app
hyperx-ngenuity-linux --hidden   start in the tray
hyperx-ngenuity-linux --quit     close the running app
hyperx-ngenuity-linux --setup    add it to the menu and allow access to the devices
hyperx-ngenuity-linux --remove   undo that; run it before "pip uninstall" """


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print(HELP)
        return
    # The modules import each other by their plain names.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if "--setup" in sys.argv:
        sys.exit(add())
    if "--remove" in sys.argv:
        sys.exit(remove())
    import main as app
    app.main()


def add():
    import desktop
    import setup
    desktop.write(desktop.MENU, desktop.entry(desktop.command()))
    setup.refresh_menu()
    print("Added to the applications menu.")
    if setup.allow_devices():
        print("Access to the devices is allowed.")
        return 0
    print("Access to the devices was not allowed. Only the equalizer and volume will work.")
    return 1


def remove():
    import audio
    import desktop
    import setup
    setup.stop_app()
    audio.remove()
    desktop.start_with_computer(False)
    if os.path.exists(desktop.MENU):
        os.remove(desktop.MENU)
    setup.refresh_menu()
    if os.path.exists(setup.RULES) or os.path.exists(setup.MODULES):
        if not setup.as_admin(f"rm -f {setup.RULES} {setup.MODULES}\n{setup.RELOAD}"):
            print("The permission files in /etc were not removed.")
            return 1
    print("Removed.")
    return 0
