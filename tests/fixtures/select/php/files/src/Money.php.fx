<?php

namespace Fx;

final class Money
{
    public static function cents(float $x): int
    {
        return (int) round($x * 100);
    }
}
