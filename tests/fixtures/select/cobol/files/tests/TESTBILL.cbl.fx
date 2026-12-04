       IDENTIFICATION DIVISION.
       PROGRAM-ID. TESTBILL.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-AMOUNT           PIC 9(5) VALUE 200.
       01  WS-TOTAL            PIC 9(5).
       PROCEDURE DIVISION.
       MAIN-PARA.
           CALL "BILLING" USING WS-AMOUNT WS-TOTAL.
           IF WS-TOTAL NOT = 230
               DISPLAY 'bill failed ' WS-TOTAL
               MOVE 1 TO RETURN-CODE
           END-IF.
           STOP RUN.
