package cmd

import "net/http"

func routes(mux *http.ServeMux) {
	mux.HandleFunc("GET /users/{id}", user)
	mux.HandleFunc("POST /users", create)
}

func user(w http.ResponseWriter, r *http.Request) {}

func create(w http.ResponseWriter, r *http.Request) {}
