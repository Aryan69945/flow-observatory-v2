import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

with redirect_stdout(sys.stderr):
    from upload_engine import inspect_file, run

if __name__ == "__main__":
    try:
        operation, raw, arg = sys.argv[1:]
        if operation == "inspect":
            result = inspect_file(Path(raw), arg)
        else:
            output = Path(arg)
            result = run(
                Path(raw), output, **json.loads((output / "contract.json").read_text())
            )
    except (ValueError, UnicodeError) as e:
        result = {"error": str(e)[:160]}
    except Exception:
        result = {
            "error": "Unable to parse or process this table within supported limits"
        }
        import traceback

        traceback.print_exc(file=sys.stderr)
    print(json.dumps(result))
