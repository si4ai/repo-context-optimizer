<?php

namespace Fx\Report;

use Fx\Tax;

final class Report
{
    public static function line(float $x): string
    {
        return 'tax=' . Tax::of($x);
    }
}
