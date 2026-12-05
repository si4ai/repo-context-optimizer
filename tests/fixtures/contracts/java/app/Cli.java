import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import picocli.CommandLine.Parameters;

@Command(name = "shop", description = "The shop.", subcommands = {Serve.class})
class Shop implements Runnable {
    @Option(names = {"-y", "--yes"}, description = "skip prompts")
    boolean yes;

    public void run() {}
}

@Command(name = "serve", description = "Serve the shop.")
class Serve implements Runnable {
    @Option(names = {"-p", "--port"})
    int port;

    @Parameters(paramLabel = "src")
    String src;

    public void run() {}
}
