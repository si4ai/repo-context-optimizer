// Orders and the order service.
syntax = "proto3";
package shop.v1;

import "shop/v1/common.proto";

message Order {
  string id = 1;
  repeated shop.v1.Money lines = 2;
}

service Orders {
  rpc Get (Order) returns (Order);
}
