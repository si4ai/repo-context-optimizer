Rails.application.routes.draw do
  root "home#index"

  namespace :api do
    resources :users, only: [:index, :show, :create]
  end
end
