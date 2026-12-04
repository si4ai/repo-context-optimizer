// Audit events: the stubs are built when the tests run, not kept in the tree.
syntax = "proto3";
package shop.v1;

message Event {
  string actor = 1;
  string action = 2;
}
