        #!/bin/bash
        set -euo pipefail

        cat > /tmp/solution_patch.diff << '__SOLUTION__'
        diff --git a/.azure-pipelines/ci.yml b/.azure-pipelines/ci.yml
index db2dd66..3fec0f8 100644
--- a/.azure-pipelines/ci.yml
+++ b/.azure-pipelines/ci.yml
@@ -20,7 +20,8 @@ steps:
     archiveFilePatterns: "$(System.ArtifactsDirectory)/package/repo-source.tar.gz"
     destinationFolder: "$(Pipeline.Workspace)/src"

-- script: |
+- bash: |
+    set -eux
     pip install --disable-pip-version-check -r "$(Pipeline.Workspace)/src/requirements_dev.txt" pytest-azurepipelines
     pip install --no-deps --disable-pip-version-check -e "$(Pipeline.Workspace)/src"
   displayName: Install package
diff --git a/HISTORY.rst b/HISTORY.rst
index 337aa1a..a8e6718 100644
--- a/HISTORY.rst
+++ b/HISTORY.rst
@@ -2,6 +2,10 @@
 History
 =======

+0.8.0
+-----
+* Support for Zocalo configuration files
+
 0.7.4 (2021-03-17)
 ------------------
 * Documentation improvements
diff --git a/contrib/site-configuration.yml b/contrib/site-configuration.yml
new file mode 100644
index 0000000..86c9716
--- /dev/null
+++ b/contrib/site-configuration.yml
@@ -0,0 +1,97 @@
+# Zocalo site configuration file
+
+# This is a YAML formatted configuration file, see for example
+# https://getopentest.org/reference/yaml-primer.html if you are not familiar
+# with YAML.
+
+# The intention of this file is to contain all site-specific configuration in a
+# sufficiently flexible format so that we can remove all configuration from the
+# source code. The approach taken in this file is close to the 12-factor best
+# practice gold standard (https://12factor.net/config) with a few exceptions.
+
+# Site configuration files need to specify a specification version. The only
+# version that exists at this time is v1.
+version: 1
+
+# Most of the entries in a configuration file are plugin configurations.
+# They follow the general format
+#
+#   unique_name:
+#     plugin: plugin_name                          # required
+#     key: value_that_is_understood_by_the_plugin  # optional
+#     ...                                          # optional
+#
+# Plugins are registered via the zocalo.configuration.plugins entry point.
+
+#
+
+# Configure a logging plugin that forwards log messages to a specific
+# graylog endpoint. All of the specifics are handled by the plugin 'graylog',
+# which is included in the zocalo package.
+graylog-live:
+  plugin: graylog
+  protocol: UDP
+  host: loghost.diamond.ac.uk
+  port: 12345
+
+# This is an alternative configuration using the same plugin, but with
+# different settings.
+graylog-alternative:
+  plugin: graylog
+  protocol: UDP
+  host: loghost.diamond.ac.uk
+  port: 12346
+
+# Configure a transport mechanism based on stomp. This uses a plugin named
+# 'stomp' which will be included in the workflows package.
+stomp-test:
+  plugin: stomp
+  username: user
+  password: 12345
+  host: stomp.server.localhost.example.com
+  port: 61613
+  prefix: zocalo
+
+# Configurations can also be contained in a separate file. These files are read
+# on demand only. You can use this to store user credentials in a secure place
+# that is only accessible by certain users. File paths can be absolute or
+# relative to the referencing configuration file.
+stomp-live:
+  /path/secrets.yml
+
+# Configuration files can reference plugins that do not exist on the system.
+# If these plugins are supposed to be loaded via an environment then a warning
+# will be logged.
+unknown:
+  plugin: a-plugin-you-dont-have
+
+# Deviating from the 12factor model, the configuration file groups
+# configurations together into environments. You can declare as many
+# environments as you like, the names may translate into command line
+# parameters, eg. "zocalo.service --live" will start from the 'live'
+# configuration, and "zocalo.service --test" from the 'test' configuration.
+# Be mindful that names you declare here may therefore collide with command
+# line parameters declared elsewhere.
+environments:
+  live:
+    # Each environment definition can contain named elements as well as a
+    # generic list of plugins to be initialised in this environment.
+    # The difference between these two only matters if you use include files:
+    # When a file is included, and it defines a matching environment and
+    # element name then the plugin configuration will be overwritten.
+    # Whereas if the included file lists plugins unterneath 'plugins:' for the
+    # same environment name the lists are concatenated.
+    transport: stomp-live
+    plugins:
+      - graylog-live
+  test:
+    transport: stomp-test
+
+# The configuration is modular. You can merge additional configuration files
+# into this file by listing them under the 'include' key.
+# Every file is loaded individually and unconditionally. All files must be
+# readable. Each file can have their own 'include:' section where further files
+# are included, these recursive includes are loaded in a depth-first manner.
+# Included files overwrite transport and plugin definitions in this file.
+include:
+  - /local/site/common_configuration.yml
diff --git a/docs/index.rst b/docs/index.rst
index 9c5f92c..d309164 100644
--- a/docs/index.rst
+++ b/docs/index.rst
@@ -7,8 +7,8 @@ Welcome to Zocalo's documentation!

    readme
    workflows
+   siteconfig
    installation
-   usage
    modules
    contributing
    authors
diff --git a/docs/siteconfig.rst b/docs/siteconfig.rst
new file mode 100644
index 0000000..f061dda
--- /dev/null
+++ b/docs/siteconfig.rst
@@ -0,0 +1,133 @@
+=============
+Configuration
+=============
+
+Zocalo will need to be customised for your specific installation to control
+aspects such as the settings for the underlying messaging framework, centralised
+logging, and more.
+
+To achieve this, Zocalo supports the concept of a site configuration file.
+An `example configuration file`_ is included in the Zocalo repository.
+
+Discovery
+---------
+
+Zocalo will, by default, look for the main configuration file at the location
+specified in the environment variable ``ZOCALO_CONFIG``.
+
+You can also specify locations directly if you use Zocalo programmatically, eg.::
+
+    import zocalo.configuration
+    zc = zocalo.configuration.from_file("/alternative/configuration.yml")
+
+or you can load configurations from a `YAML`_ string::
+
+    zc = zocalo.configuration.from_string("version: 1\n\n...")
+
+Configuration file format
+-------------------------
+
+The configuration file is in `YAML`_ format. If you are not familiar with YAML
+then this `YAML primer`_ may prove useful.
+
+This documentation describes version 1 of the configuration file format. There
+is currently no other version. Every site configuration file must declare its
+version by including, at the top level:
+.. code-block:: yaml
+
+   version: 1
+
+Beyond the version specification every configuration file can contain three
+different types of blocks:
+
+#. plugin configurations
+#. environment definitions
+#. references to further configuration files
+
+Let's look at them individually.
+
+Plugin configurations
+---------------------
+
+Each plugin configuration block follows this basic format:
+.. code-block:: yaml
+
+   some-unique-name:
+       plugin: plugin-name
+       ...
+
+The name of the plugin configuration blocks (``some-unique-name``) can be
+chosen freely, and their only restriction is that they should not collide
+with the names of other blocks that you configure -- otherwise the previous
+definition will be overwritten.
+
+The name of the plugin (``plugin-name``) on the other hand refers to a specific
+Zocalo configuration plugin.
+Through the magic of `Python entry points`_ the list of potentially available
+plugins is infinite, and you can easily develop and distribute your own,
+independently from Zocalo.
+
+Just because a plugin configuration exists does not mean that it is *active*.
+For this you will need to add the configuration to an environment and activate
+this environment (see below under :ref:`environments`).
+
+The configuration file may also include configurations for plugins that are
+not installed. This will raise a warning when you try to enable such a plugin
+configuration, but it will not cause the rest of the configuration to crash
+and burn.
+
+Zocalo already includes a few basic plugins, and others may be available to
+you via other Python packages, such as `workflows`_. A few of the included
+plugins are detailed here:
+
+Storage plugin
+^^^^^^^^^^^^^^
+
+tbd.
+
+Graylog plugin
+^^^^^^^^^^^^^^
+
+tbd.
+
+.. _environments:
+Environment definitions
+-----------------------
+
+.. code-block:: yaml
+
+  environments:
+    env-name:
+      plugins:
+        - some-unique-name
+        - ...
+
+Environments aggregate multiple plugin configuration blocks together, and
+environments are what you load to set up specific plugin configurations.
+The environment names (``env-name``) can again be chosen freely. Underneath
+environments you can optionally declare groups (here: ``plugins``). These
+groups affect the order in which the plugin configurations take effect, and
+they also play a role when a configuration file is split up across multiple
+files. If you don't specify a group name then the default group name
+``plugins`` is used.
+
+Groups are loaded alphabetically, with one exception: ``plugins`` is special
+and is always loaded last. Within each group the plugin configurations are
+loaded in the specified order.
+
+
+References to further files
+---------------------------
+
+tbd.
+
+Writing your own plugins
+========================
+
+tbd.
+
+.. _example configuration file: https://github.com/DiamondLightSource/python-zocalo/blob/main/contrib/site-configuration.yml
+.. _workflows: https://github.com/DiamondLightSource/python-workflows/tree/main/src/workflows/util/zocalo
+.. _YAML: https://en.wikipedia.org/wiki/YAML
+.. _YAML primer: https://getopentest.org/reference/yaml-primer.html
+.. _Python entry points: https://amir.rachum.com/blog/2017/07/28/python-entry-points/
diff --git a/docs/usage.rst b/docs/usage.rst
deleted file mode 100644
index 7a3857c..0000000
--- a/docs/usage.rst
+++ /dev/null
@@ -1,7 +0,0 @@
-=====
-Usage
-=====
-
-To use Zocalo in a project::
-
-    import zocalo
diff --git a/requirements_dev.txt b/requirements_dev.txt
index 60e0e3a..431d9a3 100644
--- a/requirements_dev.txt
+++ b/requirements_dev.txt
@@ -1,5 +1,7 @@
+PyYAML==5.4.1
 graypy==2.1.0
-pytest==6.2.2
+marshmallow==3.11.1
 pytest-cov==2.11.1
+pytest==6.2.2
 setuptools==56.0.0
-workflows==2.6
+workflows==2.7
diff --git a/setup.cfg b/setup.cfg
index dac35b5..2620288 100644
--- a/setup.cfg
+++ b/setup.cfg
@@ -26,9 +26,11 @@ project-urls =
 [options]
 include_package_data = True
 install_requires =
-    graypy
+    PyYAML
+    graypy>=1.0
+    marshmallow
     setuptools
-    workflows
+    workflows>=2.7
 packages = find:
 package_dir =
     =src
@@ -48,6 +50,10 @@ libtbx.precommit =
     zocalo = zocalo
 workflows.services =
     Schlockmeister = zocalo.service.schlockmeister:Schlockmeister
+zocalo.configuration.plugins =
+    graylog = zocalo.configuration.plugin_graylog:Graylog
+    storage = zocalo.configuration.plugin_storage:Storage
+    jmx = zocalo.configuration.plugin_jmx:JMX
 zocalo.wrappers =
     dummy = zocalo.wrapper:DummyWrapper

diff --git a/src/zocalo/__init__.py b/src/zocalo/__init__.py
index b85b9e1..657ce77 100644
--- a/src/zocalo/__init__.py
+++ b/src/zocalo/__init__.py
@@ -2,6 +2,7 @@

 import logging
 import socket
+import warnings

 import graypy
 import graypy.handler
@@ -13,6 +14,10 @@ __version__ = "0.7.4"
 logging.getLogger("zocalo").addHandler(logging.NullHandler())


+class ConfigurationError(Exception):
+    pass
+
+
 def enable_graylog(host="graylog2.diamond.ac.uk", port=12201, cache_dns=True):
     """
     Enable logging to a Graylog server. By default this is set up to log to
@@ -23,6 +28,13 @@ def enable_graylog(host="graylog2.diamond.ac.uk", port=12201, cache_dns=True):
     :return: graypy log handler
     """

+    warnings.warn(
+        "zocalo.enable_graylog has deprecated and will be removed in a future version. "
+        "You should use a zocalo configuration file instead",
+        DeprecationWarning,
+        stacklevel=2,
+    )
+
     # Monkeypatch graypy to support graylog log levels:
     # Translate Python integer level numbers to syslog levels
     class PythonLevelToSyslogConverter:
diff --git a/src/zocalo/cli/go.py b/src/zocalo/cli/go.py
index 454a403..bc8970c 100644
--- a/src/zocalo/cli/go.py
+++ b/src/zocalo/cli/go.py
@@ -3,10 +3,9 @@
 #   Process a datacollection
 #

-
 import getpass
 import json
-import os
+import pathlib
 import socket
 import sys
 import uuid
@@ -17,6 +16,8 @@ import workflows
 import workflows.recipe
 from workflows.transport.stomp_transport import StompTransport

+import zocalo.configuration
+
 # Example: zocalo.go -r example-xia2 527189


@@ -113,21 +114,22 @@ def run():
         default=False,
         help="Run in ActiveMQ testing (zocdev) namespace",
     )
-    default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-live.cfg"
-    allow_stomp_fallback = not any("stomp" in s.lower() for s in sys.argv)
+    zc = zocalo.configuration.from_file()
     if "--test" in sys.argv:
-        default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-testing.cfg"
-        allow_stomp_fallback = False
-    # override default stomp host
-    try:
-        StompTransport.load_configuration_file(default_configuration)
-    except workflows.Error as e:
-        print("Error: %s\n" % str(e))
-        allow_stomp_fallback = False
+        if "test" in zc.environments:
+            zc.activate_environment("test")
+    else:
+        if "live" in zc.environments:
+            zc.activate_environment("live")

     StompTransport.add_command_line_options(parser)
     (options, args) = parser.parse_args(sys.argv[1:])

+    if zc.storage and zc.storage.get("zocalo.go.fallback_location"):
+        dropfile_fallback = pathlib.Path(zc.storage["zocalo.go.fallback_location"])
+    else:
+        dropfile_fallback = False
+
     def generate_headers():
         return {
             "zocalo.go.user": getpass.getuser(),
@@ -139,12 +141,11 @@ def run():
             json.dumps({"headers": headers, "message": message}, indent=2) + "\n"
         )

-        fallback = os.path.join("/dls_sw/apps/zocalo/dropfiles", str(uuid.uuid4()))
+        fallback = dropfile_fallback / str(uuid.uuid4())
         if options.dryrun:
             print("Not storing message in %s (running with --dry-run)" % fallback)
             return
-        with open(fallback, "w") as fh:
-            fh.write(message_serialized)
+        fallback.write_text(message_serialized)
         print("Message successfully stored in %s" % fallback)

     def send_to_stomp_or_defer(message, headers=None):
@@ -152,7 +153,7 @@ def run():
             headers = generate_headers()
         if options.verbose:
             pprint(message)
-        if allow_stomp_fallback and options.dropfile:
+        if dropfile_fallback and options.dropfile:
             return write_message_to_dropfile(message, headers)
         try:
             stomp = StompTransport()
@@ -172,7 +173,7 @@ def run():
         ):
             raise
         except Exception:
-            if not allow_stomp_fallback:
+            if not dropfile_fallback:
                 raise
             print("\n\n")
             import traceback
diff --git a/src/zocalo/cli/wrap.py b/src/zocalo/cli/wrap.py
index f061a0b..a2d78fa 100644
--- a/src/zocalo/cli/wrap.py
+++ b/src/zocalo/cli/wrap.py
@@ -16,10 +16,9 @@ import workflows.recipe.wrapper
 import workflows.services.common_service
 import workflows.transport
 import workflows.util
-from workflows.transport.stomp_transport import StompTransport

+import zocalo.configuration
 import zocalo.wrapper
-from zocalo import enable_graylog


 def run():
@@ -33,11 +32,13 @@ def run():
     logging.getLogger().addHandler(console)
     log = logging.getLogger("dlstbx.wrap")

-    # Set up stomp defaults
-    default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-live.cfg"
+    zc = zocalo.configuration.from_file()
     if "--test" in cmdline_args:
-        default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-testing.cfg"
-    StompTransport.load_configuration_file(default_configuration)
+        if "test" in zc.environments:
+            zc.activate_environment("test")
+    else:
+        if "live" in zc.environments:
+            zc.activate_environment("live")

     known_wrappers = {
         e.name: e.load for e in pkg_resources.iter_entry_points("zocalo.wrappers")
@@ -109,8 +110,6 @@ def run():
     if options.verbose:
         console.setLevel(logging.DEBUG)

-    # Enable logging to graylog
-    graylog_handler = enable_graylog()
     log.info(
         "Starting wrapper for %s with recipewrapper file %s",
         options.wrapper,
@@ -137,14 +136,14 @@ def run():
             )
         instance.set_recipe_wrapper(recwrap)

-        if recwrap.environment.get("ID"):
+        if zc.graylog and recwrap.environment.get("ID"):
             # If recipe ID available then include that in all future log messages
             class ContextFilter(logging.Filter):
                 def filter(self, record):
                     record.recipe_ID = recwrap.environment["ID"]
                     return True

-            graylog_handler.addFilter(ContextFilter())
+            zc.graylog.addFilter(ContextFilter())

         if recwrap.recipe_step.get("wrapper", {}).get("task_information"):
             # If the recipe contains an extra task_information field then add this to the status display
diff --git a/src/zocalo/configuration/__init__.py b/src/zocalo/configuration/__init__.py
new file mode 100644
index 0000000..d7dccfa
--- /dev/null
+++ b/src/zocalo/configuration/__init__.py
@@ -0,0 +1,330 @@
+import functools
+import inspect
+import itertools
+import keyword
+import logging
+import operator
+import os
+import pathlib
+import typing
+
+import marshmallow as mm
+import pkg_resources
+import yaml
+
+from zocalo import ConfigurationError
+
+logger = logging.getLogger("zocalo.configuration")
+
+
+class ConfigSchema(mm.Schema):
+    version = mm.fields.Int(required=True)
+    environments = mm.fields.Dict(
+        keys=mm.fields.Str(),
+        values=mm.fields.Dict(
+            keys=mm.fields.Str(), values=mm.fields.List(mm.fields.Str())
+        ),
+    )
+    include = mm.fields.List(mm.fields.Str())
+
+
+class PluginSchema(mm.Schema):
+    plugin = mm.fields.Str(
+        required=True,
+        error_messages={"required": "definition lacks the mandatory 'plugin' key"},
+    )
+
+
+_reserved_names = {"activated", "environments", "plugin_configurations"}
+
+
+def _check_valid_plugin_name(name: str) -> bool:
+    valid = (
+        name.isidentifier()
+        and not keyword.iskeyword(name)
+        and name not in _reserved_names
+    )
+    if not valid:
+        logger.warning(
+            f"Zocalo configuration plugin '{name}' is not a valid plugin name"
+        )
+    return valid
+
+
+_configuration_plugins = {
+    e.name: e
+    for e in pkg_resources.iter_entry_points("zocalo.configuration.plugins")
+    if _check_valid_plugin_name(e.name)
+}
+
+
+@functools.lru_cache(maxsize=None)
+def _load_plugin(name: str):
+    if name not in _configuration_plugins:
+        logger.warning(f"Zocalo configuration plugin '{name}' missing")
+        return False
+    return _configuration_plugins[name].load()
+
+
+class Configuration:
+    __slots__ = tuple(
+        ["_" + name for name in _configuration_plugins]
+        + ["_" + name for name in _reserved_names]
+    )
+
+    def __init__(self, yaml_dict: dict):
+        self._activated: typing.List[str] = []
+        self._environments: typing.Dict[str, typing.List[str]] = yaml_dict.get(
+            "environments", {}
+        )
+        self._plugin_configurations: typing.Dict[
+            str, typing.Union[pathlib.Path, typing.Dict[str, typing.Any]]
+        ] = {
+            name: config
+            for name, config in yaml_dict.items()
+            if name not in ConfigSchema().fields
+        }
+        for name in _configuration_plugins:
+            setattr(self, "_" + name, None)
+
+    @property
+    def environments(self) -> typing.Set[str]:
+        return frozenset(self._environments)
+
+    @property
+    def active_environments(self) -> typing.Tuple[str]:
+        return tuple(self._activated)
+
+    def _resolve(self, plugin_configuration: str) -> bool:
+        try:
+            configuration = self._plugin_configurations[
+                plugin_configuration
+            ].read_text()
+        except PermissionError as e:
+            raise PermissionError(
+                f"Plugin configuration {plugin_configuration} could not be resolved, "
+                f"{e}"
+            ) from None
+        try:
+            yaml_dict = yaml.safe_load(configuration)
+        except yaml.MarkedYAMLError as e:
+            raise ValueError(
+                f"Plugin configuration {plugin_configuration} could not be resolved, "
+                f"could not read {self._plugin_configurations[plugin_configuration]}: {e}"
+            ) from None
+        if not isinstance(yaml_dict, dict) or not yaml_dict.get("plugin"):
+            raise ConfigurationError(
+                f"Error reading configuration for plugin {plugin_configuration}: "
+                f"Configuration file {self._plugin_configurations[plugin_configuration]} "
+                "is missing a plugin specification"
+            )
+        self._plugin_configurations[plugin_configuration] = yaml_dict
+
+    def activate_environment(self, name: str):
+        if name not in self._environments:
+            raise ValueError(f"Environment '{name}' is not defined")
+        for config_name in self._environments[name]:
+            logger.debug("Loading plugin configuration %s", config_name)
+            if isinstance(self._plugin_configurations[config_name], pathlib.Path):
+                self._resolve(config_name)
+            configuration = self._plugin_configurations[config_name]
+            plugin = _load_plugin(configuration["plugin"])
+            if plugin:
+                plugin_parameters = inspect.signature(plugin.activate).parameters
+                arguments = {"configuration": configuration, "config_object": self}
+                if not any(
+                    p.kind == inspect.Parameter.VAR_KEYWORD
+                    for p in plugin_parameters.values()
+                ):
+                    arguments = {
+                        p: arguments[p]
+                        for p in set(arguments).intersection(plugin_parameters)
+                    }
+                return_value = plugin.activate(**arguments)
+                setattr(self, "_" + configuration["plugin"], return_value)
+        self._activated.append(name)
+
+    def __str__(self):
+        environments = len(self._environments)
+        plugin_configurations = len(self._plugin_configurations)
+        unresolved = sum(
+            1
+            for conf in self._plugin_configurations.values()
+            if isinstance(conf, pathlib.Path)
+        )
+        if unresolved:
+            unresolved = f", {unresolved} of which are unresolved"
+        else:
+            unresolved = ""
+        if not self._activated:
+            activated = ""
+        elif len(self._activated) == 1:
+            activated = f", environment '{self._activated[0]}' activated"
+        else:
+            activated = f", environments {self._activated} activated"
+        return f"<ZocaloConfiguration containing {environments} environments, {plugin_configurations} plugin configurations{unresolved}{activated}>"
+
+    __repr__ = __str__
+
+
+for _plugin in _configuration_plugins:
+    if hasattr(Configuration, _plugin):
+        logger.warning(
+            f"Zocalo configuration plugin '{_plugin}' is not a valid plugin name"
+        )
+    else:
+        setattr(Configuration, _plugin, property(operator.attrgetter("_" + _plugin)))
+del _plugin
+
+
+def _read_configuration_yaml(configuration: str) -> dict:
+    yaml_dict = yaml.safe_load(configuration)
+
+    if not isinstance(yaml_dict, dict) or "version" not in yaml_dict:
+        raise ConfigurationError("Invalid configuration specified")
+    if yaml_dict["version"] != 1:
+        raise ConfigurationError(
+            f"This version of Zocalo does not understand v{yaml_dict['version']} configurations"
+        )
+
+    # Convert environment shorthands: environment lists to dictionaries
+    # and individual plugin configurations to single element lists
+    for environment in yaml_dict.setdefault("environments", {}):
+        # Convert shorthand stringsenvironment shorthand lists to dictionaries
+        if isinstance(yaml_dict["environments"][environment], dict):
+            pass
+        elif isinstance(yaml_dict["environments"][environment], list):
+            yaml_dict["environments"][environment] = {
+                "plugins": yaml_dict["environments"][environment]
+            }
+        else:
+            raise ConfigurationError(
+                f"Invalid YAML configuration: Environment {environment} is not a list or dictionary"
+            )
+        for group in yaml_dict["environments"][environment]:
+            if isinstance(yaml_dict["environments"][environment][group], list):
+                pass
+            elif isinstance(yaml_dict["environments"][environment][group], str):
+                yaml_dict["environments"][environment][group] = [
+                    yaml_dict["environments"][environment][group]
+                ]
+            else:
+                raise ConfigurationError(
+                    f"Invalid YAML configuration: Environment {environment} contains group {group} which is not a string or a list"
+                )
+
+    plugin_fields = {}
+    for key in yaml_dict:
+        if key in ConfigSchema().fields:
+            continue
+        plugin_fields[key] = mm.fields.Nested(
+            PluginSchema, unknown=mm.EXCLUDE, required=True
+        )
+        if isinstance(yaml_dict[key], str):
+            plugin_fields[key] = mm.fields.Str()
+        elif isinstance(yaml_dict[key], dict) and isinstance(
+            yaml_dict[key].get("plugin"), str
+        ):
+            plugin = _load_plugin(yaml_dict[key]["plugin"])
+            if plugin and hasattr(plugin, "Schema"):
+                plugin_fields[key] = mm.fields.Nested(
+                    plugin.Schema, unknown=mm.EXCLUDE, required=True
+                )
+
+    class _ConfigSchema(ConfigSchema):
+        class Meta:
+            include = plugin_fields
+
+    schema = _ConfigSchema()
+    try:
+        schema.load(yaml_dict, unknown=mm.RAISE)
+    except mm.ValidationError as e:
+        raise ConfigurationError(f"Invalid YAML configuration: {e}") from None
+
+    return yaml_dict
+
+
+@functools.lru_cache(maxsize=None)
+def _merge_configuration(
+    configuration: typing.Optional[str],
+    file_: typing.Optional[pathlib.Path],
+    context: pathlib.Path,
+) -> dict:
+    # Parse a passed YAML string or specified YAML file
+    parsed_files = set()
+    if file_:
+        if not file_.is_file():
+            raise ConfigurationError(f"Zocalo configuration file {file_} not found")
+        configuration = file_.read_text()
+        try:
+            parsed = _read_configuration_yaml(configuration)
+        except (ConfigurationError, yaml.MarkedYAMLError) as e:
+            raise ConfigurationError(
+                f"Error reading configuration file {file_}: {e}"
+            ) from None
+        parsed_files.add(file_)
+    elif isinstance(configuration, str):
+        parsed = _read_configuration_yaml(configuration)
+    else:
+        raise TypeError(
+            "Either a configuration string or a configuration file must be specified"
+        )
+
+    # Resolve all lazy file references relative to the specified context parameter
+    for plugin in parsed:
+        if isinstance(parsed[plugin], str):
+            parsed[plugin] = context.joinpath(parsed[plugin]).resolve()
+
+    # Recursively identify and merge external files (DFS)
+    if parsed.get("include"):
+        for include_file in parsed["include"]:
+            try:
+                file_reference = context.joinpath(include_file).resolve()
+                include = _read_configuration_yaml(file_reference.read_text())
+                assert include
+            except (ConfigurationError, yaml.MarkedYAMLError) as e:
+                raise ConfigurationError(
+                    f"Error reading configuration file {file_reference}: {e}"
+                ) from None
+        raise NotImplementedError("Importing configurations is not yet supported")
+
+    # Flatten the data structure for each environment to a deduplicated ordered list of plugins
+    for environment in parsed["environments"]:
+        # First, order groups alphabetically - except 'plugins', which always comes last
+        ordered_plugins = [
+            parsed["environments"][environment][group]
+            for group in sorted(parsed["environments"][environment])
+            if group != "plugins"
+        ]
+        ordered_plugins.append(parsed["environments"][environment].get("plugins", []))
+
+        # Flatten the individual lists and discard duplicates
+        parsed["environments"][environment] = list(
+            dict.fromkeys(itertools.chain.from_iterable(ordered_plugins))
+        )
+
+        # Ensure all referenced plugins are defined and valid
+        for plugin in parsed["environments"][environment]:
+            if plugin in ConfigSchema().fields:
+                raise ConfigurationError(
+                    f"Configuration error: environment {environment} references reserved name {plugin}"
+                )
+            if plugin not in parsed:
+                raise ConfigurationError(
+                    f"Configuration error: environment {environment} references undefined plugin {plugin}"
+                )
+
+    return parsed
+
+
+def from_file(config_file=None) -> Configuration:
+    if not config_file:
+        config_file = os.environ.get("ZOCALO_CONFIG")
+    if not config_file:
+        return Configuration({})
+    config_file = pathlib.Path(config_file)
+    return Configuration(_merge_configuration(None, config_file, config_file.parent))
+
+
+def from_string(configuration: str) -> Configuration:
+    return Configuration(_merge_configuration(configuration, None, pathlib.Path.cwd()))
diff --git a/src/zocalo/configuration/plugin_graylog.py b/src/zocalo/configuration/plugin_graylog.py
new file mode 100644
index 0000000..1e9bcaf
--- /dev/null
+++ b/src/zocalo/configuration/plugin_graylog.py
@@ -0,0 +1,64 @@
+import logging
+import socket
+
+import graypy.handler
+from marshmallow import fields, validate
+
+from zocalo.configuration import PluginSchema
+
+
+class _PythonLevelToSyslogConverter:
+    """
+    A helper class to monkeypatch graypy to support log levels in graylog.
+    This translates Python integer level numbers to syslog levels.
+    """
+
+    @staticmethod
+    def get(level, _):
+        if level < 20:
+            return 7  # DEBUG
+        elif level < 25:
+            return 6  # INFO
+        elif level < 30:
+            return 5  # NOTICE
+        elif level < 40:
+            return 4  # WARNING
+        elif level < 50:
+            return 3  # ERROR
+        elif level < 60:
+            return 2  # CRITICAL
+        else:
+            return 1  # ALERT
+
+
+class Graylog:
+    """
+    A plugin to enable logging to a Graylog server using graypy.
+    """
+
+    class Schema(PluginSchema):
+        protocol = fields.Str(validate=validate.OneOf(["UDP", "TCP"]), required=True)
+        host = fields.Str(required=True)
+        port = fields.Int(required=True)
+
+    @staticmethod
+    def activate(configuration):
+        graypy.handler.SYSLOG_LEVELS = _PythonLevelToSyslogConverter()
+
+        # Create and enable graylog handler
+        if configuration["protocol"] == "UDP":
+            handler = graypy.GELFUDPHandler
+        else:
+            handler = graypy.GELFTCPHandler
+        host = configuration["host"]
+        try:
+            # Attempt to look up the hostname only once during setup
+            host = socket.gethostbyname(host)
+        except Exception:
+            pass
+        graylog = handler(host, configuration["port"], level_names=True)
+        logger = logging.getLogger()
+        logger.addHandler(graylog)
+
+        # Return the handler, which may be useful to attach filters to it.
+        return graylog
diff --git a/src/zocalo/configuration/plugin_jmx.py b/src/zocalo/configuration/plugin_jmx.py
new file mode 100644
index 0000000..8c556d6
--- /dev/null
+++ b/src/zocalo/configuration/plugin_jmx.py
@@ -0,0 +1,16 @@
+from marshmallow import fields
+
+from zocalo.configuration import PluginSchema
+
+
+class JMX:
+    class Schema(PluginSchema):
+        host = fields.Str(required=True)
+        port = fields.Int(required=True)
+        base_url = fields.Str(required=True)
+        username = fields.Str(required=True)
+        password = fields.Str(required=True)
+
+    @staticmethod
+    def activate(configuration):
+        return configuration
diff --git a/src/zocalo/configuration/plugin_storage.py b/src/zocalo/configuration/plugin_storage.py
new file mode 100644
index 0000000..8214967
--- /dev/null
+++ b/src/zocalo/configuration/plugin_storage.py
@@ -0,0 +1,6 @@
+class Storage:
+    @staticmethod
+    def activate(configuration, config_object):
+        storage = config_object.storage or {}
+        storage.update(configuration)
+        return storage
diff --git a/src/zocalo/service/__init__.py b/src/zocalo/service/__init__.py
index 540c72b..9992eba 100644
--- a/src/zocalo/service/__init__.py
+++ b/src/zocalo/service/__init__.py
@@ -14,6 +14,7 @@ import workflows.contrib.start_service
 from workflows.transport.stomp_transport import StompTransport

 import zocalo
+import zocalo.configuration


 def start_service():
@@ -52,20 +53,25 @@ class ServiceStarter(workflows.contrib.start_service.ServiceStarter):
         self.log = logging.getLogger("zocalo.service")
         self.log.setLevel(logging.DEBUG)

-        # Enable logging to graylog
-        zocalo.enable_graylog()
-
     def __init__(self):
         # initialize logging
-        self.setup_logging()
+        self._zc = zocalo.configuration.from_file()

         # change settings when in live mode
         default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-testing.cfg"
         if "--live" in sys.argv:
             self.use_live_infrastructure = True
             default_configuration = "/dls_sw/apps/zocalo/secrets/credentials-live.cfg"
+            if "live" in self._zc.environments:
+                self._zc.activate_environment("live")
         else:
             self.use_live_infrastructure = False
+        self.setup_logging()
+
+        if "graylog" not in self._zc.plugin:
+            # Enable logging to graylog
+            zocalo.enable_graylog()
+
         if os.path.exists(default_configuration):
             StompTransport.load_configuration_file(default_configuration)

diff --git a/src/zocalo/util/jmxstats.py b/src/zocalo/util/jmxstats.py
index d9797ac..defa7b8 100644
--- a/src/zocalo/util/jmxstats.py
+++ b/src/zocalo/util/jmxstats.py
@@ -1,17 +1,20 @@
 #
 # simple API to obtain JMX information
 #
-# Point to a configuration file to use it, eg:
-#  jmx = JMXAPI('/dls_sw/apps/zocalo/secrets/credentials-jmx-access.cfg')
-# Then can access objects with eg.
+# Point to a Zocalo configuration object with a loaded jmx plugin instance to use it, eg:
+#  zc = zocalo.configuration.from_string("...")
+#  zc.activate_environment("environment-with-a-jmx-plugin-configuration")
+#  jmx = JMXAPI(zc)
+# Then you can access objects with eg.
 #  jmx.java.lang(type="Memory")
 #  jmx.org.apache.activemq(type="Broker", brokerName="localhost/TotalConsumerCount")


 import base64
-import configparser
 import json
-import urllib
+import urllib.request
+
+import zocalo.configuration


 class JMXAPIPath:
@@ -38,22 +41,16 @@ class JMXAPI:
     """Access to JMX via the Joloika/REST API to obtain monitoring information
     from a running JVM."""

-    def __init__(
-        self, configfile="/dls_sw/apps/zocalo/secrets/credentials-jmx-access.cfg"
-    ):
-        cfgparser = configparser.ConfigParser(allow_no_value=True)
-        if not cfgparser.read(configfile):
-            raise RuntimeError("Could not read from configuration file %s" % configfile)
-        host = cfgparser.get("jmx", "host")
-        port = cfgparser.get("jmx", "port")
-        base = cfgparser.get("jmx", "baseurl")
-        self.url = "http://{host}:{port}/{baseurl}/read/".format(
-            host=host, port=port, baseurl=base
-        )
-        self.authstring = b"Basic " + base64.b64encode(
-            cfgparser.get("jmx", "username").encode("utf-8")
+    def __init__(self, zc: zocalo.configuration.Configuration):
+        if not zc.jmx:
+            raise zocalo.ConfigurationError(
+                "There are no JMX credentials configured in your environment"
+            )
+        self.url = f"http://{zc.jmx['host']}:{zc.jmx['port']}/{zc.jmx['baseurl']}/read/"
+        self._authstring = b"Basic " + base64.b64encode(
+            zc.jmx["username"].encode("utf-8")
             + b":"
-            + cfgparser.get("jmx", "password").encode("utf-8")
+            + zc.jmx["password"].encode("utf-8")
         )

     def __getattribute__(self, attribute):
@@ -74,7 +71,7 @@ class JMXAPI:
         req = urllib.request.Request(
             complete_url, headers={"Accept": "application/json"}
         )
-        req.add_header("Authorization", self.authstring)
+        req.add_header("Authorization", self._authstring)
         handler = urllib.request.urlopen(req)
         returncode = handler.getcode()
         if returncode != 200:
@@ -83,7 +80,10 @@ class JMXAPI:


 if __name__ == "__main__":
-    jmx = JMXAPI()
+    zc = zocalo.configuration.from_file()
+    if "live" in zc.environments:
+        zc.activate_environment("live")
+    jmx = JMXAPI(zc)
     from pprint import pprint

     mem = jmx.java.lang(type="Memory")
diff --git a/tests/configuration/test_configuration.py b/tests/configuration/test_configuration.py
new file mode 100644
index 0000000..e93c443
--- /dev/null
+++ b/tests/configuration/test_configuration.py
@@ -0,0 +1,294 @@
+import logging
+import os
+from unittest import mock
+
+import pytest
+
+import zocalo.configuration
+
+sample_configuration = """
+version: 1
+
+graylog:
+  plugin: graylog
+  protocol: UDP
+  host: localhost
+  port: 12201
+
+constants:
+  plugin: storage
+  order:
+    - cream
+    - jam
+  oxford_comma: undecided
+
+sane-constants:
+  plugin: storage
+  oxford_comma: yes
+  units: metric
+
+environments:
+  live:
+    plugins:
+      - constants
+      - sane-constants
+  partial:
+    plugins:
+      - constants
+  part-2:
+    - sane-constants
+  empty: {}
+"""
+
+
+def _assert_configuration_is_empty(zc):
+    assert zc.environments == frozenset({})
+    assert "0 environments" in str(zc)
+    assert "0 plugin configurations" in str(zc)
+
+
+def test_return_empty_configuration_if_no_path_specified():
+    with mock.patch.dict(os.environ, {"ZOCALO_CONFIG": ""}):
+        zc = zocalo.configuration.from_file()
+    _assert_configuration_is_empty(zc)
+
+
+def test_loading_minimal_valid_configuration():
+    zc = zocalo.configuration.from_string("version: 1")
+    _assert_configuration_is_empty(zc)
+
+
+def test_cannot_load_unversioned_yaml_files():
+    with pytest.raises(zocalo.ConfigurationError, match="Invalid configuration"):
+        zocalo.configuration.from_string("value: 1")
+
+
+def test_cannot_load_unknown_configuration_file_versions():
+    with pytest.raises(zocalo.ConfigurationError, match="not understand"):
+        zocalo.configuration.from_string("version: 0")
+
+
+def test_loading_minimal_valid_configuration_from_file(tmp_path):
+    config_file = tmp_path.joinpath("config.yml")
+    config_file.write_text("version: 1")
+    zc = zocalo.configuration.from_file(os.fspath(config_file))
+    _assert_configuration_is_empty(zc)
+    zc = zocalo.configuration.from_file(config_file)
+    _assert_configuration_is_empty(zc)
+    with mock.patch.dict(os.environ, {"ZOCALO_CONFIG": os.fspath(config_file)}):
+        zc = zocalo.configuration.from_file()
+    _assert_configuration_is_empty(zc)
+
+
+def test_cannot_load_missing_file(tmp_path):
+    with pytest.raises(zocalo.ConfigurationError, match="not found"):
+        zocalo.configuration.from_file(tmp_path / "missing.yml")
+
+
+def test_cannot_load_invalid_file(tmp_path):
+    config = tmp_path / "invalid.yml"
+    config.write_text("x: y: z:")
+    with pytest.raises(zocalo.ConfigurationError, match="invalid.yml"):
+        zocalo.configuration.from_file(config)
+
+
+def test_loading_sample_configuration():
+    zc = zocalo.configuration.from_string(sample_configuration)
+
+    assert zc.environments == frozenset({"live", "partial", "part-2", "empty"})
+    assert "4 environments" in str(zc)
+    assert "3 plugin configurations" in str(zc)
+
+
+def test_cannot_load_inconsistent_configuration():
+    with pytest.raises(zocalo.ConfigurationError):
+        zocalo.configuration.from_string(
+            """
+            version: 1
+            environments:
+              failure:
+                - unreferenced-plugin
+            """
+        )
+
+
+def test_cannot_load_configuration_where_environments_specifies_plugin_as_string():
+    with pytest.raises(zocalo.ConfigurationError, match="invalid-spec"):
+        zocalo.configuration.from_string(
+            """
+            version: 1
+            environments:
+              invalid-spec: constants
+            constants:
+              plugin: storage
+            """
+        )
+
+
+def test_cannot_activate_missing_environment():
+    zc = zocalo.configuration.from_string("version: 1")
+    with pytest.raises(ValueError):
+        zc.activate_environment("live")
+    assert zc.active_environments == ()
+    assert "live" not in str(zc)
+
+
+def test_activate_an_empty_environment():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("empty")
+    assert zc.active_environments == ("empty",)
+    assert "empty" in str(zc)
+
+
+def test_activate_one_environment():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("live")
+    assert zc.active_environments == ("live",)
+    with pytest.raises(AttributeError):
+        zc.active_environments = ("this-should-not-be-writeable",)
+    assert "live" in str(zc)
+
+
+def test_activate_multiple_environments():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("partial")
+    zc.activate_environment("part-2")
+    assert zc.active_environments == ("partial", "part-2")
+    assert "partial" in str(zc)
+    assert "part-2" in str(zc)
+
+
+@pytest.mark.parametrize("name", ("include", "environments", "version"))
+def test_environment_can_not_reference_reserved_name(name):
+    with pytest.raises(zocalo.ConfigurationError, match="reserved"):
+        zocalo.configuration.from_string(
+            f"""
+            version: 1
+            environments:
+              test:
+                - {name}
+            """
+        )
+
+
+def test_unknown_plugin_definition_triggers_a_warning(caplog):
+    unique_plugin_name = "testcase_for_an_unknown_plugin"
+    with caplog.at_level(logging.WARNING):
+        zc = zocalo.configuration.from_string(
+            f"""
+            version: 1
+            undefined-plugin:
+              plugin: {unique_plugin_name}
+            """
+        )
+    assert unique_plugin_name in caplog.text
+    assert not hasattr(zc, unique_plugin_name)
+
+
+def test_configuration_can_specify_a_missing_resolution_file(tmp_path):
+    zocalo.configuration.from_string(
+        f"""
+        version: 1
+        unused-plugin:
+          {tmp_path / 'missing_file'}
+        """
+    )
+
+
+@mock.patch("pathlib.io.open")
+def test_configuration_can_specify_an_unreadable_resolution_file(mock_open, tmp_path):
+    mock_open.side_effect = PermissionError("Access denied to mock file")
+    zc = zocalo.configuration.from_string(
+        f"""
+        version: 1
+        forbidden-plugin:
+          {tmp_path / 'forbidden_file'}
+        environments:
+         forbidden:
+           - forbidden-plugin
+        """
+    )
+    with pytest.raises(PermissionError):
+        zc.activate_environment("forbidden")
+
+
+def test_plugins_can_be_configured_in_an_external_file(tmp_path):
+    external_plugin = tmp_path / "external.yml"
+    external_plugin.write_text(
+        """
+        plugin: storage
+        value: sentinel
+        """
+    )
+    zc = zocalo.configuration.from_string(
+        f"""
+        version: 1
+        external:
+          {tmp_path / 'external.yml'}
+        environments:
+          ext:
+            - external
+        """
+    )
+    assert "1 of" in str(zc)
+    zc.activate_environment("ext")
+    assert "1 of" not in str(zc)
+    assert zc.storage["value"] == "sentinel"
+
+
+@pytest.mark.xfail(raises=NotImplementedError, strict=True)
+def test_loading_modular_configuration_from_string(tmp_path):
+    secondary_file = tmp_path / "config.yml"
+    secondary_file.write_text(sample_configuration)
+
+    zc = zocalo.configuration.from_string(
+        f"""
+        version: 1
+        include:
+          - {secondary_file}
+        """
+    )
+    assert zc.environments
+
+
+@pytest.mark.xfail(raises=NotImplementedError, strict=True)
+def test_loading_modular_configuration_from_file(tmp_path):
+    secondary_file = tmp_path / "config.yml"
+    secondary_file.write_text(sample_configuration)
+    primary_file = tmp_path / "primary.yml"
+    primary_file.write_text(
+        f"""
+        version: 1
+        include:
+          - config.yml
+        """
+    )
+
+    zc = zocalo.configuration.from_file(primary_file)
+    assert zc.environments
+
+
+def test_cannot_load_modular_configuration_with_missing_reference(tmp_path):
+    secondary_file = tmp_path / "non-existing-file.yml"
+
+    with pytest.raises(FileNotFoundError):
+        zocalo.configuration.from_string(
+            f"""
+            version: 1
+            include:
+              - {secondary_file}
+            """
+        )
+
+
+def test_cannot_load_modular_configuration_with_broken_reference(tmp_path):
+    secondary_file = tmp_path / "invalid.yml"
+    secondary_file.write_text("x: y: z:")
+    with pytest.raises(zocalo.ConfigurationError, match="invalid.yml"):
+        zocalo.configuration.from_string(
+            f"""
+            version: 1
+            include:
+              - {secondary_file}
+            """
+        )
diff --git a/tests/configuration/test_plugin_graylog.py b/tests/configuration/test_plugin_graylog.py
new file mode 100644
index 0000000..e41fd40
--- /dev/null
+++ b/tests/configuration/test_plugin_graylog.py
@@ -0,0 +1,48 @@
+from unittest import mock
+
+import pytest
+
+import zocalo.configuration
+
+sample_configuration = """
+version: 1
+
+graylog:
+  plugin: graylog
+  protocol: UDP
+  host: localhost
+  port: 12201
+
+environments:
+  live:
+    - graylog
+"""
+
+
+@mock.patch("zocalo.configuration.plugin_graylog.graypy")
+@mock.patch("zocalo.configuration.plugin_graylog.graypy.handler")
+@mock.patch("zocalo.configuration.plugin_graylog.logging")
+def test_plugin_sets_up_logging(logging, handler, graypy):
+    zc = zocalo.configuration.from_string(sample_configuration)
+    graypy.GELFUDPHandler.assert_not_called()
+    logging.getLogger.return_value.addHandler.assert_not_called()
+
+    zc.activate_environment("live")
+    graypy.GELFUDPHandler.assert_called_once_with("127.0.0.1", 12201, level_names=True)
+    relevant_handler = graypy.GELFUDPHandler.return_value
+    logging.getLogger.return_value.addHandler.assert_called_once_with(relevant_handler)
+    assert zc.graylog == relevant_handler
+
+
+def test_invalid_configuration_is_rejected():
+    with pytest.raises(zocalo.ConfigurationError, match="TCP"):
+        zocalo.configuration.from_string(sample_configuration.replace("UDP", "banana"))
+
+    with pytest.raises(zocalo.ConfigurationError, match="host"):
+        zocalo.configuration.from_string(
+            """
+            version: 1
+            graylog:
+              plugin: graylog
+            """
+        )
diff --git a/tests/configuration/test_plugin_jmx.py b/tests/configuration/test_plugin_jmx.py
new file mode 100644
index 0000000..d900d83
--- /dev/null
+++ b/tests/configuration/test_plugin_jmx.py
@@ -0,0 +1,41 @@
+import pytest
+
+import zocalo.configuration
+
+sample_configuration = """
+version: 1
+
+example:
+  plugin: jmx
+  host: localhost
+  port: 8080
+  base_url: /somewhere
+  username: admin
+  password: admin
+
+environments:
+  live:
+    - example
+"""
+
+
+def test_plugin_makes_jmx_config_available():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    assert zc.jmx is None
+    zc.activate_environment("live")
+    assert isinstance(zc.jmx, dict)
+    assert zc.jmx["host"] == "localhost"
+
+
+def test_invalid_configuration_is_rejected():
+    with pytest.raises(zocalo.ConfigurationError, match="integer"):
+        zocalo.configuration.from_string(sample_configuration.replace("8080", "banana"))
+
+    with pytest.raises(zocalo.ConfigurationError, match="username"):
+        zocalo.configuration.from_string(
+            """
+            version: 1
+            failure:
+              plugin: jmx
+            """
+        )
diff --git a/tests/configuration/test_plugin_storage.py b/tests/configuration/test_plugin_storage.py
new file mode 100644
index 0000000..18fbbd7
--- /dev/null
+++ b/tests/configuration/test_plugin_storage.py
@@ -0,0 +1,66 @@
+import zocalo.configuration
+
+sample_configuration = """
+version: 1
+
+some-constants:
+  plugin: storage
+  this: that
+  one: other
+
+empty-plugin:
+  plugin: storage
+
+environments:
+  some:
+    - some-constants
+  empty:
+    - empty-plugin
+  overwrite:
+    plugins:
+      - constants
+      - sane-constants
+  nothing: {}
+
+constants:
+  plugin: storage
+  order:
+    - cream
+    - jam
+  oxford_comma: undecided
+
+sane-constants:
+  plugin: storage
+  oxford_comma: yes
+  units: metric
+"""
+
+
+def test_assert_plain_configuration_object_does_not_have_storage_attribute():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    assert zc.storage is None
+    zc.activate_environment("nothing")
+    assert zc.storage is None
+
+
+def test_plugin_is_available():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("empty")
+    assert zc.storage is not None
+
+
+def test_simple_plugin_usage():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("some")
+
+    assert zc.storage["this"] == "that"
+    assert zc.storage["one"] == "other"
+
+
+def test_multi_plugin_usage():
+    zc = zocalo.configuration.from_string(sample_configuration)
+    zc.activate_environment("overwrite")
+
+    assert len(zc.storage["order"]) == 2
+    assert zc.storage["units"] == "metric"
+    assert zc.storage["oxford_comma"] is True
diff --git a/tests/test_graylog.py b/tests/test_graylog.py
index ab16d24..e8f073e 100644
--- a/tests/test_graylog.py
+++ b/tests/test_graylog.py
@@ -3,13 +3,16 @@

 from unittest import mock

+import pytest
+
 import zocalo


 @mock.patch("zocalo.logging")
 @mock.patch("zocalo.graypy")
 def test_that_graypy_is_correctly_initialised(graypy, logging):
-    zocalo.enable_graylog(host="127.0.0.2", port=mock.sentinel.port)
+    with pytest.deprecated_call():
+        zocalo.enable_graylog(host="127.0.0.2", port=mock.sentinel.port)
     logging.getLogger.return_value.addHandler.assert_called_once_with(
         graypy.GELFUDPHandler.return_value
     )
@@ -20,7 +23,8 @@ def test_that_graypy_is_correctly_initialised(graypy, logging):
 @mock.patch("zocalo.logging")
 @mock.patch("zocalo.graypy")
 def test_that_graypy_is_using_sensible_defaults(graypy, logging):
-    zocalo.enable_graylog(cache_dns=False)
+    with pytest.deprecated_call():
+        zocalo.enable_graylog(cache_dns=False)
     graypy.GELFUDPHandler.assert_called_once()
     call_args = graypy.GELFUDPHandler.call_args[0]
     assert len(call_args) == 2
@@ -31,7 +35,8 @@ def test_that_graypy_is_using_sensible_defaults(graypy, logging):
 @mock.patch("zocalo.logging")
 @mock.patch("zocalo.graypy")
 def test_that_the_hostname_is_resolved(graypy, logging):
-    zocalo.enable_graylog(host="github.com")
+    with pytest.deprecated_call():
+        zocalo.enable_graylog(host="github.com")
     graypy.GELFUDPHandler.assert_called_once()
     call_args = graypy.GELFUDPHandler.call_args[0]
     assert len(call_args) == 2
@@ -41,7 +46,8 @@ def test_that_the_hostname_is_resolved(graypy, logging):
 @mock.patch("zocalo.logging")
 @mock.patch("zocalo.graypy")
 def test_that_python_log_levels_are_translated_to_graylog_levels(graypy, logging):
-    zocalo.enable_graylog(cache_dns=False)
+    with pytest.deprecated_call():
+        zocalo.enable_graylog(cache_dns=False)
     assert graypy.handler.SYSLOG_LEVELS.get(10, None) == 7
     assert graypy.handler.SYSLOG_LEVELS.get(42, 20) == 3
     assert graypy.handler.SYSLOG_LEVELS.get(100, "banana") == 1

        __SOLUTION__

        cd /workspace/python-zocalo

        git apply --verbose /tmp/solution_patch.diff 2>&1 || \
        patch --fuzz=5 -p1 -i /tmp/solution_patch.diff 2>&1
