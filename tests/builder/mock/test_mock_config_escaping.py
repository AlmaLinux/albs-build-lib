"""
Mock configuration rendering tests: user controlled values must never be
able to inject Python code into a mock configuration file.
"""

import collections
import io

import pytest

from albs_build_lib.builder.mock.mock_config import (
    MockBindMountPluginConfig,
    MockChrootFile,
    MockConfig,
    to_mock_config_text_block,
)
from albs_build_lib.builder.mock.yum_config import (
    YumConfig,
    YumRepositoryConfig,
)

INJECTION = '"""\n__builtins__["INJECTED"] = True\n"""'


def tree():
    return collections.defaultdict(tree)


def execute_config(text):
    """Executes a mock configuration the same way mock does it."""
    config_opts = tree()
    config_opts['plugin_conf']['bind_mount_opts']['dirs'] = []
    namespace = {'config_opts': config_opts}
    # "str" is exposed so that a successful injection would be able to run
    builtins = {'True': True, 'False': False, 'None': None, 'str': str}
    namespace['__builtins__'] = builtins
    exec(compile(text, 'mock.cfg', 'exec'), namespace)  # noqa: S102
    assert 'INJECTED' not in builtins
    assert set(namespace) == {'config_opts', '__builtins__'}
    return namespace['config_opts']


@pytest.mark.parametrize(
    'text',
    [
        '',
        'plain text\n',
        INJECTION,
        'a \\ b \\\\ c \\n d \\" e',
        'line continuation \\\nnext line',
        '"',
        '""',
        '"""',
        '""""',
        'ends with quote"',
        'ends with slash\\',
        "single ' quotes '''",
        'carriage\rreturn',
        'unicode: é中',
    ],
)
def test_text_block_round_trip(text):
    literal = to_mock_config_text_block(text)
    config = execute_config('config_opts["x"] = {0}\n'.format(literal))
    assert config['x'] == text


def test_text_block_rejects_nul():
    with pytest.raises(ValueError):
        to_mock_config_text_block('a\0b')


def test_text_block_rejects_non_string():
    with pytest.raises(ValueError):
        to_mock_config_text_block(b'bytes')


def test_text_block_keeps_plain_text_readable():
    assert to_mock_config_text_block('a\nb\n') == '"""a\nb\n"""'


@pytest.mark.parametrize(
    'content',
    [
        'export A="1"\n',
        INJECTION,
        '%__spec_install_post \\\n    %{nil}\n',
    ],
)
def test_chroot_file_content_is_escaped(content):
    chroot_file = MockChrootFile('etc/profile.d/test.sh', content)
    config = execute_config(chroot_file.render_config())
    assert config['files'] == {'etc/profile.d/test.sh': content}


def test_chroot_file_name_is_escaped():
    name = 'etc/a"]=1\n__builtins__["INJECTED"]=True\n#'
    config = execute_config(MockChrootFile(name, 'x').render_config())
    assert config['files'] == {name: 'x'}


def test_bind_mounts_are_escaped():
    mounts = [
        ('/srv/a', '/srv/a'),
        ('/srv/b", "x"));__builtins__["INJECTED"]=True;(("', '/b'),
        ('/srv/c\\', '/c'),
    ]
    plugin = MockBindMountPluginConfig(True, mounts)
    config = execute_config(plugin.render_config())
    assert config['plugin_conf']['bind_mount_opts']['dirs'] == mounts
    assert config['plugin_conf']['bind_mount_enable'] is True


def test_bind_mounts_plain_rendering():
    plugin = MockBindMountPluginConfig(True, [('/a', '/b')])
    assert plugin.render_config() == (
        'config_opts["plugin_conf"]["bind_mount_enable"] = True\n'
        'config_opts["plugin_conf"]["bind_mount_opts"]["dirs"]'
        '.append(("/a", "/b"))\n'
    )


def make_yum_config(**kwargs):
    repo = YumRepositoryConfig(
        repositoryid='cl7-os',
        name='cl7-os',
        priority='1',
        baseurl='http://example.com/cl7/os/x86_64/',
    )
    return YumConfig(rpmverbosity='info', repositories=[repo], **kwargs)


def test_yum_config_plain_rendering_is_unchanged():
    config = make_yum_config(exclude='test-package')
    assert config.render_config() == (
        'config_opts["yum.conf"] = """\n'
        '[main]\nassumeyes = 1\ncachedir = /var/cache/yum\ndebuglevel = 1\n'
        'exclude = test-package\ngpgcheck = 0\nlogfile = /var/log/yum.log\n'
        'obsoletes = 1\nreposdir = /dev/null\nretries = 20\n'
        'rpmverbosity = info\nsyslog_device = \nsyslog_ident = mock\n\n'
        '[cl7-os]\nbaseurl = http://example.com/cl7/os/x86_64/\n'
        'enabled = 1\nname = cl7-os\npriority = 1\n\n"""\n'
    )


@pytest.mark.parametrize(
    'exclude',
    [
        INJECTION,
        'pkg"""+__import__("os").system("id")+"""',
        'pkg\n[evil]',
        'pkg;id',
        'pkg$(id)',
        ['good', 'bad"'],
        ['good', 'bad\\'],
        42,
    ],
)
def test_yum_config_rejects_bad_exclude(exclude):
    with pytest.raises(ValueError):
        make_yum_config(exclude=exclude)


@pytest.mark.parametrize(
    'exclude, expected',
    [
        ('kernel*', 'kernel*'),
        ('foo bar-devel python3.11-*', 'foo bar-devel python3.11-*'),
        (' a,b  c ', 'a b c'),
        (['a', 'b*', 'c?.x86_64'], 'a b* c?.x86_64'),
        ('perl-[A-Z]* gcc-c++ 1:foo-2.0~rc1^git', None),
    ],
)
def test_yum_config_accepts_package_globs(exclude, expected):
    config = make_yum_config(exclude=exclude)
    rendered = execute_config(config.render_config())['yum.conf']
    if expected is None:
        expected = exclude
    assert '\nexclude = {0}\n'.format(expected) in rendered


def test_yum_config_empty_exclude_is_skipped():
    config = make_yum_config(exclude=' ')
    assert 'exclude' not in config.render_config()


@pytest.mark.parametrize('option', ['proxy', 'cachedir', 'syslog_ident'])
def test_yum_config_rejects_multiline_values(option):
    with pytest.raises(ValueError):
        make_yum_config(**{option: 'value\n[evil]\nbaseurl=http://x/'})
    with pytest.raises(ValueError):
        make_yum_config(**{option: 'value\r\nx'})


@pytest.mark.parametrize('option', ['proxy', 'cachedir', 'syslog_ident'])
def test_yum_config_escapes_single_line_values(option):
    value = 'x""" + str(__builtins__.update(INJECTED=True)) + """\\'
    config = make_yum_config(**{option: value})
    rendered = execute_config(config.render_config())['yum.conf']
    assert '\n{0} = {1}\n'.format(option, value) in rendered


def test_yum_repository_rejects_injection():
    with pytest.raises(ValueError):
        YumRepositoryConfig(
            repositoryid='repo',
            name='repo',
            baseurl='http://x/\n[evil]',
        ).render_config()
    with pytest.raises(ValueError):
        YumRepositoryConfig(
            repositoryid='repo]\n[evil',
            name='repo',
            baseurl='http://x/',
        ).render_config()
    with pytest.raises(ValueError):
        YumRepositoryConfig(
            repositoryid='repo',
            name='repo',
            baseurl=['http://x/', 'http://y/\n[evil]'],
        ).render_config()


def test_yum_repository_escapes_values():
    name = 'repo """ name \\ with quotes'
    repo = YumRepositoryConfig(
        repositoryid='repo',
        name=name,
        baseurl=['http://x/"""', 'http://y/'],
    )
    config = YumConfig(repositories=[repo])
    rendered = execute_config(config.render_config())['yum.conf']
    assert '\nname = {0}\n'.format(name) in rendered
    assert '\nbaseurl = http://x/"""\n\t        http://y/\n' in rendered


def test_full_mock_config_is_safe():
    mock_config = MockConfig(
        target_arch='x86_64',
        yum_config=make_yum_config(proxy='http://p/"""'),
        chroot_setup_cmd='install bash',
        module_enable=['nodejs:18', 'x"]; INJECTED = 1; #'],
    )
    mock_config.add_file(MockChrootFile('etc/x', INJECTION))
    mock_config.add_plugin(MockBindMountPluginConfig(True, [('/a"', '/b')]))
    fd = io.StringIO()
    mock_config.dump_to_file(fd)
    config = execute_config(fd.getvalue())
    assert config['files']['etc/x'] == INJECTION
    assert config['module_enable'] == ['nodejs:18', 'x"]; INJECTED = 1; #']
