package cmd

import "github.com/spf13/cobra"

var port int

var rootCmd = &cobra.Command{
	Use:   "shop",
	Short: "Run the shop.",
}

var serveCmd = &cobra.Command{
	Use:   "serve [dir]",
	Short: "Serve the shop over HTTP.",
}

func newSyncCmd() *cobra.Command {
	cmd := &cobra.Command{Use: "sync", Short: "Sync items."}
	cmd.Flags().BoolP("dry-run", "n", false, "print only")
	return cmd
}

func init() {
	rootCmd.PersistentFlags().StringVar(&cfgFile, "config", "", "config file")
	serveCmd.Flags().IntVarP(&port, "port", "p", 8080, "port to listen on")
	rootCmd.AddCommand(serveCmd, newSyncCmd())
}

// Execute runs the root command.
func Execute() error { return rootCmd.Execute() }
