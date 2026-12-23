#include "lib.h"
#include <stdlib.h>
static int twice(int x) { return add(x, x); }
/* Add two numbers. */
int add(int a, int b) { return a + b; }
/* Program entry point. */
int main(void) { return twice(LIMIT); }
