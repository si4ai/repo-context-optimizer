require "thor"

# The shop command line.
class Shop < Thor
  class_option :yes, type: :boolean, aliases: "-y", desc: "Skip prompts."

  desc "serve SRC", "Serve the shop."
  method_option :port, type: :numeric, aliases: "-p", desc: "Port to bind."
  def serve(src)
    puts src
  end
end
