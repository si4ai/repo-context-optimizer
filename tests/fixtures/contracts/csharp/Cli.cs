using System.CommandLine;

namespace Shop;

public static class Cli
{
    public static RootCommand Build()
    {
        var port = new Option<int>(new[] { "-p", "--port" }, "Port to bind.");
        var src = new Argument<string>("src", "Source directory.");
        var serve = new Command("serve", "Serve the shop.") { port, src };
        var shop = new RootCommand("The shop.");
        shop.AddCommand(serve);
        return shop;
    }
}
