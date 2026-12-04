      * Formats an amount as a print line.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SHOW.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY LAYOUT.
       LINKAGE SECTION.
       01  LK-AMOUNT           PIC 9(5).
       01  LK-TEXT             PIC X(9).
       PROCEDURE DIVISION USING LK-AMOUNT LK-TEXT.
       MAIN-PARA.
           MOVE LK-AMOUNT TO PL-AMOUNT.
           MOVE PRINT-LINE TO LK-TEXT.
           GOBACK.
