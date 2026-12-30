#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.

"""The Docker image's startup order.

s6-overlay runs services at the same time unless a file in dependencies.d says that one waits for another.
"""

from pathlib import Path

import pytest

SERVICES = Path(__file__).resolve().parents[2] / 'docker/root/etc/s6-overlay/s6-rc.d'


@pytest.mark.parametrize('service, waits_for', [
    # init-config comes after the base image has given the app user its PUID and PGID.
    # Without this, /config is given to the image's default user, 911.
    ('init-bookbagofholding-config', 'init-config'),
    # The base image finishes its own setup only after ours
    ('init-config-end', 'init-bookbagofholding-config'),
    # init-services comes after all setup, so the app never starts before /config is ready
    ('svc-bookbagofholding', 'init-services'),
])
def test_service_waits_for(service, waits_for):
    assert (SERVICES / service / 'dependencies.d' / waits_for).is_file()
