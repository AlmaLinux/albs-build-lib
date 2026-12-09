"""
Yum section configuration of a mock configuration file.
"""


import re
from configparser import ConfigParser
from io import StringIO

from .mock_config import to_mock_config_text_block

# characters which are allowed in a yum "exclude" option item: package names,
# versions, epochs, architectures and shell-style glob patterns
EXCLUDE_ITEM_RE = re.compile(r'^[A-Za-z0-9_.+*?:~^\[\]-]+$')
# yum repository (section) names must not contain configparser markup
SECTION_NAME_RE = re.compile(r'^[^\[\]\s]+$')


class BaseYumConfig():
    """Base class for YUM configuration generators"""

    @staticmethod
    def render_config_section(section, options):
        if not isinstance(section, str) or not SECTION_NAME_RE.match(section):
            raise ValueError(
                'invalid yum repository section name {0!r}'.format(section)
            )
        cfg = ConfigParser()
        cfg.add_section(section)
        for key, value in sorted(options.items()):
            if key == 'repositoryid':
                continue
            elif key in (
                'assumeyes',
                'best',
                'enabled',
                'gpgcheck',
                'obsoletes',
                'module_hotfixes',
            ):
                cfg.set(section, key, BaseYumConfig.render_bool_option(value))
            elif key in ('debuglevel', 'retries'):
                cfg.set(section, key, str(value))
            elif key == 'syslog_device':
                cfg.set(
                    section,
                    key,
                    BaseYumConfig.check_single_line(key, value).strip(),
                )
            elif key == 'baseurl':
                if isinstance(value, (list, tuple)):
                    value = "\n        ".join(
                        BaseYumConfig.check_single_line(key, url).strip()
                        for url in value
                    )
                else:
                    value = BaseYumConfig.check_single_line(key, value)
                cfg.set(section, key, value.strip())
            elif key == 'failovermethod':
                if value not in ('roundrobin', 'priority'):
                    raise ValueError(
                        'unsupported failovermethod value {0}'.format(value)
                    )
                cfg.set(section, key, value)
            else:
                cfg.set(
                    section,
                    key,
                    BaseYumConfig.check_single_line(
                        key, BaseYumConfig.trim_non_empty_string(key, value)
                    ),
                )
        fd = StringIO()
        cfg.write(fd)
        fd.flush()
        fd.seek(0)
        return fd.read()

    @staticmethod
    def render_bool_option(value):
        """
        Converts a provided value to the yum configuration boolean value.

        Parameters
        ----------
        value : str or bool or int
            A value to convert.

        Returns
        -------
        str
            A yum configuration boolean value.
        """
        return '1' if value and value != '0' else '0'

    @staticmethod
    def trim_non_empty_string(key, value):
        """
        Verifies that given value is a non-empty string.

        Parameters
        ----------
        key : str
            An attribute name to provide an informative error description.
        value : str
            A string value for checking.

        Returns
        -------
        str
            A trimmed non-empty string.

        Raises
        ------
        ValueError
            If value is not a string or it is empty.
        """
        if not isinstance(value, str) or not value.strip():
            raise ValueError('{0} must be a non-empty string'.format(key))
        return value

    @staticmethod
    def check_single_line(key, value):
        """
        Verifies that given value is a string without line breaks or other
        control characters, so it can't inject additional options or
        sections into the generated configuration.

        Parameters
        ----------
        key : str
            An attribute name to provide an informative error description.
        value : str
            A string value for checking.

        Returns
        -------
        str
            The same value.

        Raises
        ------
        ValueError
            If value is not a string or it contains control characters.
        """
        if not isinstance(value, str):
            raise ValueError('{0} must be a string'.format(key))
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError(
                '{0} must not contain line breaks or control '
                'characters'.format(key)
            )
        return value

    @staticmethod
    def normalize_exclude(value):
        """
        Validates a yum "exclude" option value and converts it to a
        whitespace separated string.

        Parameters
        ----------
        value : str or list or tuple
            Package names or glob patterns to exclude, either as a
            whitespace (or comma) separated string or as a list.

        Returns
        -------
        str
            Whitespace separated list of package patterns.

        Raises
        ------
        ValueError
            If any item contains characters which aren't allowed in a package
            name glob pattern.
        """
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, (list, tuple)):
            raise ValueError('exclude must be a string or a list')
        items = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError('exclude items must be strings')
            BaseYumConfig.check_single_line('exclude', item)
            items.extend(item.replace(',', ' ').split())
        for item in items:
            if not EXCLUDE_ITEM_RE.match(item):
                raise ValueError(
                    'invalid exclude package pattern {0!r}'.format(item)
                )
        return ' '.join(items)


class YumConfig(BaseYumConfig):
    """YUM section of a mock configuration file"""

    def __init__(
        self,
        assumeyes=True,
        cachedir='/var/cache/yum',
        debuglevel=1,
        exclude=None,
        gpgcheck=False,
        logfile='/var/log/yum.log',
        obsoletes=True,
        proxy=None,
        reposdir='/dev/null',
        retries=20,
        syslog_device='',
        syslog_ident='mock',
        rpmverbosity='info',
        repositories=None,
        module_platform_id=None,
        best=None,
    ):
        """
        Yum configuration initialization.

        Parameters
        ----------
        assumeyes : bool, optional
            Assume that the answer to any question which would be asked is yes.
        cachedir : str, optional
            Yum cache storage directory.
        debuglevel : int, optional
            Turns up or down the amount of things that are printed (0 - 10).
        exclude : str, optional
            Packages to exclude from yum update
        gpgcheck : bool, optional
            Check GPG signatures if True.
        logfile : str, optional
            Log file path.
        obsoletes : bool, optional
            Include package obsoletes in dependencies calculation if True.
        proxy : str, optional
            Proxy server URL.
        reposdir : str, optional
            Absolute path to the directory where .repo files are located,
            usually we don't need it in mock.
        retries : int, optional
            Number of tries to retrieve a file before returning an error.
        syslog_device : str, optional
            Syslog messages log URL. Usually we don't need it in mock.
        syslog_ident : str, optional
            Program name for syslog messages.
        rpmverbosity : str, optional
            Debug level to for rpm scriptlets, the supported values are:
            info, critical, emergency, error, warn or debug.
        repositories : list, optional
            Yum repositories list.
        module_platform_id : str, optional
            Target (modular) platform name and stream, see `man dnf.conf`
            for details.
        best : bool, optional

        """
        if rpmverbosity is not None and rpmverbosity not in (
            'info',
            'critical',
            'emergency',
            'error',
            'warn',
            'debug',
        ):
            raise ValueError(
                'invalid rpmverbosity value "{0}"'.format(rpmverbosity)
            )
        self.__data = {
            k: v
            for (k, v) in iter(list(locals().items()))
            if k not in ('self', 'repositories') and v is not None
        }
        if 'exclude' in self.__data:
            exclude = self.normalize_exclude(self.__data['exclude'])
            if exclude:
                self.__data['exclude'] = exclude
            else:
                del self.__data['exclude']
        # validate options early, before the configuration is rendered
        self.render_config_section('main', self.__data)
        self.__repos = {}
        if repositories:
            for repo in repositories:
                self.add_repository(repo)

    def add_repository(self, repo):
        """
        Adds a YUM repository to the configuration.

        Parameters
        ----------
        repo : RepositoryConfig
            A YUM repository.

        Raises
        ------
        ValueError
            If repository name isn't unique for this configuration or given
            repository type isn't supported.
        """
        if not isinstance(repo, YumRepositoryConfig):
            raise ValueError(
                'repository type {0} is not supported'.format(type(repo))
            )
        if repo.name in self.__repos:
            raise ValueError(
                'repository {0} is already added'.format(repo.name)
            )
        self.__repos[repo.name] = repo

    def render_config(self):
        """
        Generates the yum.conf mock configuration option.

        Returns
        -------
        str
            ``config_opts["yum.conf"]`` definition, the yum configuration is
            rendered as an escaped Python string literal since mock executes
            its configuration files as Python code.
        """
        yum_conf = '\n' + self.render_config_section('main', self.__data)
        for _, repo in sorted(self.__repos.items()):
            yum_conf += repo.render_config()
        return 'config_opts["yum.conf"] = {0}\n'.format(
            to_mock_config_text_block(yum_conf)
        )


# TODO: Make sure that there is no conflicts
class YumRepositoryConfig(BaseYumConfig):
    """Yum repository configuration generator"""

    def __init__(
        self,
        repositoryid,
        name,
        priority=None,
        baseurl=None,
        mirrorlist=None,
        enabled=True,
        failovermethod=None,
        gpgcheck=None,
        gpgkey=None,
        username=None,
        password=None,
        sslverify=None,
        module_hotfixes=None,
        exclude=None,
    ):
        """
        Yum repository initialization.

        Parameters
        ----------
        repositoryid : str
            A unique name for each repository, single word.
        name : str
            A human readable repository description.
        priority : str
            A repository priority
        baseurl : str or list or None
            A URL to the directory where 'repodata' directory is located.
            Multiple URLs could be provided as a list.
        mirrorlist : str or None
            A URL to the file containing a list of baseurls.
        enabled : bool or int or None
            Enable (True or 1) or disable (False or 0) this repository.
        failovermethod : str or None
            Either 'roundrobin' or 'priority'.
        gpgcheck : bool or int or None
            Perform a GPG signature check on packages if True / 1.
        gpgkey : str or None
            An URL of the repository GPG key.
        username : str or None
            HTTP Basic authentication login.
        password : str or None
            HTTP Basic authentication password.
        sslverify : str or None
            Enable SSL certificate verification if set to 1.

        Notes
        -----
        See yum.conf(5) man page for detailed arguments description.
        """
        self.__data = {
            k: v
            for (k, v) in locals().items()
            if k != 'self' and v is not None
        }
        if 'exclude' in self.__data:
            exclude = self.normalize_exclude(self.__data['exclude'])
            if exclude:
                self.__data['exclude'] = exclude
            else:
                del self.__data['exclude']

    def render_config(self):
        """
        Generates a yum repository configuration.

        Returns
        -------
        str
            A YUM repository configuration.
        """
        section = self.trim_non_empty_string(
            'repositoryid', self.__data['repositoryid']
        )
        return self.render_config_section(section, self.__data)

    @property
    def name(self):
        """
        Repository name.

        Returns
        -------
        str
        """
        return self.__data['name']
