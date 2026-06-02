def add_silver(userid, gameid,count, optype, linkid,credent):
    headers = {"Content-Type": "application/json"}
    url = "http://silversvcb.uc108.org:1505/api/Silver/DoDeposit"
    data = {
        "OpType": optype,  # 1是保险箱，2是游戏，3是后备箱
        "OperationID": 590301,  # 发放：590301。
        # "OperationID": 1590701  #扣除
        "UserID": userid,
        "GameID": gameid,  # 设置游戏内的银子需要填写gameid。川麻:283;苏麻：40
        "IP": "192.168.1.1",
        "Description": "string",
        "Deposit": count,
        "ExDeposit": 0,
        "ClientType": 0,
        "PayPwd": "",
        "ExtInfo": "",
        "LinkId": linkid,
        "PlatformID": 59,  # 159是扣除，59是增加
        "SignDate": "20200319",
        "Credential": credent
        # "Credential": "22140475D1375A014618D3666E84AA64"  #扣除银子
    }


add_silver()