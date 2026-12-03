<?php

require __DIR__ . '/bootstrap.php';

use Fx\Units;

exit(Units::km(1500) === 1.5 ? 0 : 1);
