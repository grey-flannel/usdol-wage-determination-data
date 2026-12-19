"""Copy schema/wage-determination.json from the model repository, at the tag of the installed model version.

The model repository writes the schema and checks in CI that it is current, so this repository keeps a copy rather
than a second writer that could drift.
"""

from importlib.metadata import version
from pathlib import Path

import httpx


SCHEMA_URL = ('https://raw.githubusercontent.com/grey-flannel/usdol-wage-determination-model/{version}/schema/'
              'wage-determination.json')
SCHEMA_PATH = Path('schema/wage-determination.json')


def main():
    model_version = version('usdol-wage-determination-model')
    response = httpx.get(SCHEMA_URL.format(version=model_version), timeout=30, follow_redirects=True)
    response.raise_for_status()
    SCHEMA_PATH.write_bytes(response.content)
    print(f'{SCHEMA_PATH}: model {model_version}, {len(response.content)} bytes')


if __name__ == '__main__':
    main()
