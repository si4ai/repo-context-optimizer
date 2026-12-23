"""Ruby route extractor: Rails routes files and Sinatra."""
from rco.core.model import SourceFile
from rco.lang.ruby.http import RubyHttpExtractor


def read(text, path="x.rb"):
    return RubyHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


RAILS = '''Rails.application.routes.draw do
  root "home#index"
  get "/health", to: "health#show"
  namespace :admin do
    resources :users, only: [:index, :show]
  end
  scope "/api" do
    post "login", to: "s#create"
  end
  resources :posts do
    member do
      get :preview
    end
    collection do
      get "recent"
    end
    resources :comments, except: [:destroy]
  end
  resource :profile
  match "/m", to: "x#y", via: [:get, :post]
end
'''

SINATRA = '''require "sinatra"
get "/hi" do
  "x"
end
post "/up" do
  hash.get "key"
end
get :x
'''


def test_rails_routes_follow_namespaces_scopes_and_resources():
    got = names(read(RAILS, "config/routes.rb"))
    assert got[:5] == ["GET /", "GET /health", "GET /admin/users", "GET /admin/users/:id", "POST /api/login"]
    assert "GET /posts/:id/preview" in got and "GET /posts/recent" in got
    assert "GET /posts/:post_id/comments/:id" in got and not any(n.startswith("DELETE /posts/:post_id") for n in got)
    assert "PATCH /profile" in got and "GET /profile/edit" in got
    assert "GET /m" in got and "POST /m" in got


def test_a_plain_ruby_file_counts_only_calls_with_a_leading_slash():
    assert names(read(SINATRA, "app.rb")) == ["GET /hi", "POST /up"]


def test_a_spec_file_is_not_read():
    assert RubyHttpExtractor().claims("spec/app_spec.rb") is False
