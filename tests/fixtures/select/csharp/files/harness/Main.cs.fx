using System;
using System.Reflection;

public static class Harness
{
    public static int Main(string[] args)
    {
        var t = Assembly.GetExecutingAssembly().GetType("Fx.Tests." + args[0], true)!;
        var ok = (bool)t.GetMethod("Run")!.Invoke(null, null)!;
        Console.WriteLine(args[0] + (ok ? " ok" : " FAILED"));
        return ok ? 0 : 1;
    }
}
