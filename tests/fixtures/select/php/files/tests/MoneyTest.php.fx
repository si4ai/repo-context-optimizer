<?php

require __DIR__ . '/bootstrap.php';

use Fx\Money;

exit(Money::cents(1.5) === 150 ? 0 : 1);
