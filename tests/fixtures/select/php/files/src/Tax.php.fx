<?php

namespace Fx;

final class Tax
{
    public const RATE = 0.1;

    public static function of(float $x): int
    {
        return Money::cents($x * self::RATE);
    }
}
