<?php

namespace Fx;

final class Units
{
    public static function km(float $m): float
    {
        return $m / 1000;
    }
}
