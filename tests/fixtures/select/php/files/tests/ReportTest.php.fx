<?php

require __DIR__ . '/bootstrap.php';

use Fx\Report\Report;

exit(Report::line(10) === 'tax=100' ? 0 : 1);
