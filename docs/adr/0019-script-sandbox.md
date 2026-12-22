# 0019: Sandbox for scripts

## Context

An LLM writes Python scripts that make [variants of exercises](0022-exercise-variants.md). It writes them from the documents of the user, so a malicious document can cause a harmful script. The app must run a script without danger for the files, the keys and the computer of the user.

## Decision

`run_script(script, seed)` in `api/services/sandbox.py` runs a script and returns the text that it prints. A script can use the standard library, sympy and numpy. It gets the seed as `SEED`, and `random` starts with this seed. The hash seed of Python is constant. Thus, an equal seed gives an equal result.

A failure gives a `ScriptError`. Its message can go to the LLM: the last 2,000 characters of the error output, or the limit that the script reached. The home folder is `~` in this message.

### Isolation

| | Linux | macOS |
| --- | --- | --- |
| Tool | bubblewrap | `sandbox-exec` |
| Files to read | `/usr`, the system libraries, Python and its packages | The system libraries, Python and its packages |
| Files to write | `/tmp` in memory, 16 MiB | One temporary folder |
| Network | None | None |
| Other processes | Not visible | No signals |

- The script does not see the home folder, the repository, `.env`, `STORAGE_DIR`, `/etc`, `/proc` or `/dev`. Only the names of the folders that lead to Python and its packages are visible.
- The environment has only the variables that Python needs.
- On Linux, the script has no capabilities and cannot make user namespaces. A seccomp filter refuses sockets, new processes, System V memory, the key store of the kernel, and other functions that a script does not need. The filter supports x86_64 and aarch64. On other processors, the sandbox does not work.

### Limits

| Limit | Value |
| --- | --- |
| Time | 1 minute |
| Memory | 1 GiB (Linux only) |
| Printed text | 64 KiB |
| Size of a file | 1 MiB |
| Open files | 64 |
| New processes | None |

The app stops all processes of the script at the end, at a limit, and when its task is cancelled.

### If the sandbox does not work

- An installed tool can be blocked, for example by AppArmor on Ubuntu or in a container. Thus, the app runs a small script to examine the sandbox. It does this one time for each process, before the first script.
- Without a sandbox that works, `can_run_scripts()` is false and `run_script()` refuses. The app never changes to a run without a sandbox by itself.
- `SCRIPTS_WITHOUT_SANDBOX=true` permits scripts without the sandbox, for users who run the app in their own container or virtual machine. If the sandbox works, the app uses it also with this variable. Without the sandbox, the clean environment, the temporary folder and the limits stay.
- `make setup`, `make run` and `make deploy` show a warning with the cause and the solution. `make run` does the check while the servers start.

### Alternatives

- A container for each script needs access to Docker, which has the rights of root, and starts more slowly.
- Restricted Python and lists of permitted functions are not a security boundary.
- Pyodide in WebAssembly needs one more runtime, and is slower.

## Consequences

- A script with sympy needs approximately 0.4 seconds, and one without packages 0.02 seconds. The check needs approximately 0.6 seconds, and 2 seconds after an update of sympy, because it writes the bytecode of the packages. The sandbox cannot write it.
- The sandbox does not protect against an error in the kernel, in bubblewrap or in `sandbox-exec`.
- A script can use one processor core and 1 GiB for 1 minute. Thus, a maximum of two scripts run at the same time. The others wait, and their time starts after the wait.
- The sandbox does not examine the output. The code that uses it must treat the output as text from an unknown source.
- Without the sandbox, a script can read and change all files of the user, use the network, and stop the app. If the app also runs as root, a script can start processes that continue after its end.
- On macOS, memory has no limit, because macOS refuses this limit. Apple marks `sandbox-exec` as deprecated. The profile is not tested on macOS. If it does not work, scripts do not run.
- Python installations with libraries outside `/usr`, for example on NixOS, do not work in the sandbox.
