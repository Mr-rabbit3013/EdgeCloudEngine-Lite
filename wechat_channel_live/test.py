
import requests
import json
#一键注册
def register_new(username):
    #value = {"UserType":user_type,"RegFrom":31,"OSName":6,"RecommenderID":11,"MobileHardInfo":_hardinfo,"sex":0,"RegIP":"192.168.0.1","DownloadGroup":6}
    data={
        "UserName": username,
        "NickName": "",
        "Password": "123456",
        "RegFrom": "3003",
        "RegIP": "172.16.7.5",
        "UserType": 0,
        "Sex": -1,
        "OSName": 8,
        "DownloadGroup": 88,
        "StatExtInfo": {
            "ChannelID": "1000001572",
            "PkgType": 100,
            "RecommenderID": "1000001572",
            "PfVersion": "5.9.0",
            "Sys": 6
        },
        "MobileHardInfo": {
            "WifiID": "111111111111111",
            "SystemID": "111111111111111",
            "ImeiID": "111111111111111",
            "ImsiID": "111111111111111",
            "SimSerialNO": "111111111111111"
        }
    }
    headers = {"Content-Type": "application/json"}
    url_register = "http://sdk.tcy365.org:1505/register/register"
    res = requests.post(url_register,json=data,headers=headers)
    response =json.loads(res.text)
    print(res.text)
    return response


register_new('影子2号')