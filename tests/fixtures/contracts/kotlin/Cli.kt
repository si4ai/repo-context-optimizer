import picocli.CommandLine.Command
import picocli.CommandLine.Option

@Command(name = "shop", description = "The shop.")
class Shop {
    @Option(names = ["-y", "--yes"])
    var yes: Boolean = false

    @Command(name = "serve", description = "Serve the shop.")
    fun serve(@Option(names = ["-p", "--port"]) port: Int) {}
}
