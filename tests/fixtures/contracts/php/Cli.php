<?php

namespace Shop;

use Symfony\Component\Console\Attribute\AsCommand;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputArgument;
use Symfony\Component\Console\Input\InputOption;

#[AsCommand(name: 'shop:serve', description: 'Serve the shop.')]
class ServeCommand extends Command
{
    protected function configure(): void
    {
        $this
            ->addOption('port', 'p', InputOption::VALUE_REQUIRED, 'Port to bind.')
            ->addArgument('src', InputArgument::REQUIRED, 'Source directory.');
    }
}
