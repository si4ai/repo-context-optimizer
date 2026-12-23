import ArgumentParser

struct Shop: ParsableCommand {
    static let configuration = CommandConfiguration(
        commandName: "shop", abstract: "The shop.", subcommands: [Serve.self])

    @Flag(name: .shortAndLong, help: "Skip prompts.") var yes = false
}

struct Serve: ParsableCommand {
    static let configuration = CommandConfiguration(abstract: "Serve the shop.")

    @Option(name: .shortAndLong, help: "Port to bind.") var port: Int
    @Argument(help: "Source directory.") var src: String
}
