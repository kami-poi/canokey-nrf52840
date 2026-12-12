# SPDX-License-Identifier: Apache-2.0
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import card_io


TestError = card_io.CardToolError


def reader_parser(description):
    parser = argparse.ArgumentParser(description=description)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--list-readers", action="store_true", help="list Windows PC/SC readers")
    target.add_argument("--reader", help="exact reader name from --list-readers")
    parser.add_argument("--destructive", action="store_true", help="allow changes to the test device")
    return parser


def require(condition, message):
    if not condition:
        raise TestError(message)


def reader_target(args, effect):
    if args.list_readers:
        card_io.list_readers(args)
        return None
    require(args.destructive, f"{effect} Use --destructive on a dedicated test device.")
    reader = card_io.find_reader(args.reader)
    print(f"Reader: {reader}", flush=True)
    return reader


def expect_status(connection, command, expected, operation):
    response, status = card_io.transmit(connection, command, operation)
    require(status == expected, f"{operation}: expected SW {expected:04X}, received {status:04X}.")
    return response


def executable(name, *locations):
    candidates = (shutil.which(name), *locations)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise TestError(f"Install {name} and add its bin directory to PATH.")


def program_files():
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files"))


def run(operation, argv, *, data=b"", env=None, failure=None, timeout=240):
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, timeout=timeout)
    if failure is not None:
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        require(result.returncode != 0 and failure.casefold() in output.casefold(),
                f"{operation}: expected failure containing {failure!r}, got {output.strip()!r}.")
    elif result.returncode != 0:
        details = result.stderr or result.stdout
        message = details.decode("utf-8", errors="replace").strip()
        raise TestError(f"{operation} exited with code {result.returncode}. {message}")
    return result.stdout


def entry(main):
    try:
        main()
    except (TestError, OSError, subprocess.TimeoutExpired, EOFError) as error:
        sys.exit(f"FAIL: {error}")
    except KeyboardInterrupt:
        sys.exit("Interrupted.")
