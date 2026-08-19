# spaze__phpstan-disallowed-calls-107


`disallowedSuperglobals` with `allowIn` doesn't seem to work when referencing a trait
I'm trying out the new [disallowedSuperglobals rule](https://github.com/spaze/phpstan-disallowed-calls/pull/105) while allowing a use inside trait:
```neon
parameters:
    disallowedSuperglobals:
        -
            superglobal: '$_SERVER'
            message: 'use <fg=yellow>Symfony\Component\HttpFoundation\Request</> object instead'
            allowIn:
                - **/src/Infrastructure/Persistence/Doctrine/DBAL/QueryBuffering.php
                - **/src/Kernel.php
```

It seems that [the fix for traits](https://github.com/spaze/phpstan-disallowed-calls/pull/103) doesn't work for super globals. 

I get this error:

```
Using $_SERVER is forbidden, use Symfony\Component\HttpFoundation\Request object instead
↳ src/Core/SearchBundle/CliCommand/IndexUsersCommand.php:24
↳ src/Infrastructure/Persistence/.../DBAL/QueryBuffering.php:24
```

/cc @ekisu @spaze
