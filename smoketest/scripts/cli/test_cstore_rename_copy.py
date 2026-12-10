#!/usr/bin/env python3
#
# Copyright (C) VyOS Inc.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 2 or later as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

import re
import subprocess
import unittest

from base_vyostest_shim import VyOSUnitTestSHIM
from vyos.configquery import ConfigTreeQuery

CLI_SHELL_API = '/bin/cli-shell-api'
RENAME = '/opt/vyatta/sbin/my_rename'
COPY = '/opt/vyatta/sbin/my_copy'

route_path = ['protocols', 'static']
host_path = ['system', 'static-host-mapping']


class TestCstoreRenameCopy(VyOSUnitTestSHIM.TestCase):
    @classmethod
    def setUpClass(cls):
        super(TestCstoreRenameCopy, cls).setUpClass()
        if cls._session.vyconf_backend():
            raise unittest.SkipTest('rename/copy here exercise the legacy backend')
        # ensure we can also run this test on a live system - so lets clean
        # out the current configuration :)
        cls.cli_delete(cls, route_path)
        cls.cli_delete(cls, host_path)

    def tearDown(self):
        self.cli_delete(route_path)
        self.cli_delete(host_path)
        self.cli_commit()
        # always forward to base class
        super().tearDown()

    def run_at_level(self, cmd, level, args):
        # rename and copy act on tag nodes at the current edit level
        env = dict(self._session.get_session_env())
        edit_env = subprocess.check_output(
            [CLI_SHELL_API, 'getEditEnv'] + level, env=env
        ).decode()
        for k, v in re.findall(r"export (VYATTA_\w+_LEVEL)='([^']*)'", edit_env):
            env[k] = v
        return subprocess.run(
            [cmd] + args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )

    def assertCommand(self, cmd, level, args):
        result = self.run_at_level(cmd, level, args)
        self.assertEqual(0, result.returncode, msg=result.stdout.decode())

    def test_rename_copy_without_slash(self):
        self.cli_set(host_path + ['host-name', 'a.vyos.net', 'inet', '192.0.2.1'])
        self.cli_commit()

        self.assertCommand(
            RENAME, host_path, ['host-name', 'a.vyos.net', 'to', 'host-name', 'b.vyos.net']
        )
        self.assertCommand(
            COPY, host_path, ['host-name', 'b.vyos.net', 'to', 'host-name', 'c.vyos.net']
        )
        self.cli_commit()

        config = ConfigTreeQuery()
        self.assertFalse(config.exists(host_path + ['host-name', 'a.vyos.net']))
        for name in ['b.vyos.net', 'c.vyos.net']:
            self.assertEqual(
                '192.0.2.1',
                config.value(host_path + ['host-name', name, 'inet']),
            )

    def test_rename_copy_with_slash(self):
        # tag values containing '/' are stored escaped on disk (T1963)
        self.cli_set(route_path + ['route', '10.0.0.0/8', 'blackhole', 'distance', '200'])
        self.cli_commit()

        self.assertCommand(
            RENAME, route_path, ['route', '10.0.0.0/8', 'to', 'route', '10.0.0.0/16']
        )
        self.assertCommand(
            COPY, route_path, ['route', '10.0.0.0/16', 'to', 'route', '10.1.0.0/16']
        )
        self.cli_commit()

        config = ConfigTreeQuery()
        self.assertFalse(config.exists(route_path + ['route', '10.0.0.0/8']))
        for prefix in ['10.0.0.0/16', '10.1.0.0/16']:
            self.assertEqual(
                '200',
                config.value(route_path + ['route', prefix, 'blackhole', 'distance']),
            )

        frrconfig = self.getFRRconfig('ip route', end_marker='')
        self.assertNotIn('ip route 10.0.0.0/8 ', frrconfig)
        self.assertIn('ip route 10.0.0.0/16 blackhole 200', frrconfig)
        self.assertIn('ip route 10.1.0.0/16 blackhole 200', frrconfig)


if __name__ == '__main__':
    unittest.main(verbosity=2, failfast=VyOSUnitTestSHIM.TestCase.debug_on())
