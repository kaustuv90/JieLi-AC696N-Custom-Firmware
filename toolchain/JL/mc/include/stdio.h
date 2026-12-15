#ifndef MY_STDIO_H
#define MY_STDIO_H
#define	__P(x)   x
extern int printf __P (( char*, ...));
extern int sprintf __P ((char*, __const char*, ...));
#endif
