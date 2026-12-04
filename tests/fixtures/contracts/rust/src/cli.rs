use clap::{Parser, Subcommand};

/// The shop.
#[derive(Parser)]
#[command(name = "shop")]
struct Cli {
    /// skip prompts
    #[arg(short, long)]
    yes: bool,

    #[command(subcommand)]
    cmd: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Serve the shop.
    Serve {
        #[arg(short, long)]
        port: u16,
        src: String,
    },
}
