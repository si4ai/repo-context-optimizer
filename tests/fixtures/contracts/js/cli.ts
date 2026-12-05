import { Command } from "commander";

const program = new Command();
program.name("shop");
program
  .command("serve")
  .description("Serve the shop")
  .option("-p, --port <n>", "port")
  .option("--verbose");
program.command("build <src>").option("--prod");
