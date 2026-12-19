// The trace samples each rising edge before nonblocking updates.
`timescale 1ns/1ps
module bench #(parameter POLICY=2);
    reg clk=0, rst, adc_tick, m_ready;
    reg signed [15:0] adc_data;
    wire [15:0] adc_seq, lost, f_seq, m_seq;
    wire [2:0] level;
    wire admit, drop, store, pop, overflow, f_take, f_gap, m_valid, m_short;
    wire signed [15:0] f_data, m_data;
    stream_decimator #(.POLICY(POLICY)) dut(.*);

    integer src, logfd, n;
    initial begin
        src = $fopen("drive.txt","r");
        logfd = $fopen("ports.txt","w");
        if (!src || !logfd) $fatal(1,"file error");
        while (!$feof(src)) begin
            n = $fscanf(src,"%d %d %d %d\n",rst,adc_tick,adc_data,m_ready);
            if (n != 4) $fatal(1,"bad stimulus");
            #5 clk = 1;
            $fdisplay(logfd,"%0d %b %b %b %b %0d %0d %b %b %b %0d %0d %b %0d %0d %b",
                       adc_seq,admit,drop,store,pop,level,lost,overflow,
                       f_take,f_gap,f_seq,f_data,m_valid,m_seq,m_data,m_short);
            #5 clk = 0;
        end
        $fclose(src);
        $fclose(logfd);
        $finish;
    end
endmodule
