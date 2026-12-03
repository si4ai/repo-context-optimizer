<?php

spl_autoload_register(function (string $c): void {
    $f = __DIR__ . '/../src/' . str_replace('\\', '/', substr($c, 3)) . '.php';
    if (is_file($f)) {
        require $f;
    }
});
