#!/usr/bin/env python3
import cmd
import sys

# ASCII Welcome Banner
BANNER = r"""
================================================================
                    iotsec.tools v1.0
================================================================
"""

class CustomCLI(cmd.Cmd):
    # Prompt customization (uses ANSI color codes)
    prompt = "\033[1;34miotsec.tools\033[0m> "
    intro = f"\033[1;32m{BANNER}\033[0m\nType 'help' or '?' to view available commands.\n"

    # ------------------------------------------------------------------
    # Standard commands
    # ------------------------------------------------------------------
    def do_X(self, arg):
        # ...
        print("X")

    def do_exit(self, arg):
        """Exit the interactive CLI shell"""
        print("[+] Exiting shell.")
        return True  # Returning True signals the cmdloop to stop

    def do_EOF(self, arg):
        """Handle Ctrl+D gracefully"""
        print()
        return self.do_exit(arg)

    # ------------------------------------------------------------------
    # Special commands
    # ------------------------------------------------------------------
    def default(self, line):
        """
        Triggered when input doesn't match any 'do_*' method
        Handles special input commands
        """

    def emptyline(self):
        """Do nothing when an empty line (pressing Enter) is submitted."""
        pass

# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------
if __name__ == "__main__":
    try:
        # Check if arguments were passed to the script directly
        if len(sys.argv) > 1:
            cli = CustomCLI()
            cli.onecmd(" ".join(sys.argv[1:]))

        else:
            # Interactive REPL loop 
            CustomCLI().cmdloop()
        
    except KeyboardInterrupt:
        print("\n[!] Exiting...")
        sys.exit(0)