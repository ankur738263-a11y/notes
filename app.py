from ast import Add
# import jsonify
from flask import (
    Flask,
    render_template,
    redirect,
    render_template_string,
    url_for,
    request,
    session,
    jsonify
)
import sqlite3

import json
db = "db"
app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = True
# Required for session system
app.secret_key = "supersecretkey"

def connect_sql():
    conn = sqlite3.connect("notes.db")
    curser = conn.cursor()
    return curser, conn



def open_json(file):
    with open(file, "r") as file:
            users = json.load(file)
    return users


# def save_json(file):

@app.route('/', methods=["GET", "POST"])
def home():
    if "user" in session:
        
        username = session["user"]
        return redirect(url_for("dashboard"))
    if request.method == 'POST': 

        username = request.form.get('username')
        password = request.form.get('password')
        if db == "json":
        # Read users
            users = open_json("login.json")

        # Check duplicate username
            for user in users:

                if user["username"] == username:

                    return render_template(
                        'register.html',
                        error="Username already exists"
                    )

        # Create new user
            new_user = {
                "username": username,
                "password": password
            }

        # Add user
            users.append(new_user)

        # Save file
            with open("login.json", "w") as file:
                json.dump(users, file, indent=4)

        # REMEMBER USER
            session["user"] = username

            return redirect(url_for('dashboard'))
        else :
            cur = connect_sql()
            try:
                cur[0].execute("""
CREATE TABLE IF NOT EXISTS login(
                        ID INTEGER PRIMARY KEY AUTOINCREMENT ,
                        username VARCHAR(50) NOT NULL UNIQUE,
                        password_hash TEXT NOT NULL,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP);


""")
                cur[0].execute(
                """INSERT INTO login(username,password_hash) VALUES(?,?)
                """, (username, password)
            )
                
                cur[1].commit()
                cur[0].close()
                
            except sqlite3.IntegrityError:
                 return render_template(
                        'register.html',
                        error="Username already exists"
                    )


            session["user"] = username

            return redirect(url_for('dashboard'))
            
    return render_template('register.html')


@app.route('/login', methods=["GET", "POST"])
def login():
    if "user" in session:

        username = session["user"]
        return redirect(url_for("dashboard"))
    if request.method == "POST":

        username = request.form.get("username")
        password = request.form.get("password")

        with open("login.json", "r") as file:
            users = json.load(file)

        # Check login
        for user in users:

            if (
                user["username"] == username
                and user["password"] == password
            ):

                # Remember user
                session["user"] = username

                return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid username or password"
        )

    return render_template('login.html')


@app.route('/dashboard')
def dashboard():

    # Check if logged in
    if "user" in session:
        
        username = session["user"]
       
     

        return render_template("dashboard.html", username=username)

    return redirect(url_for("login"))

@app.route('/create-note', methods=["GET", "POST"])
def createnote():

    if "user" not in session:
        return redirect(url_for("login"))

    username = session["user"]

    if request.method == "POST":

        data = request.get_json()

        title = data["title"]
        content = data["content"]
        try:
            with open("notes.json", "r") as file:
                posts = json.load(file)
        except FileNotFoundError:
            posts = []

        user_found = False

        for user in posts:

            if user["username"] == username:

                new_note = {
                    "title": title,
                    "content": content
                }

                user["content"].append(new_note)

                user_found = True

                break

        # If user does not exist
        if not user_found:

            new_user = {

                "username": username,
                "content": [
                    {
                        
                        "title": title,
                        "content": content
                    }
                ]
            }

            posts.append(new_user)

        with open("notes.json", "w") as file:
            json.dump(posts, file, indent=4)

        return jsonify({
            "message": "Successfully added"
        })

    return render_template("create.html")




   

@app.route('/logout')
def logout():

    session.pop("user", None)

    return redirect(url_for("login"))

@app.route('/allnotes')
def allnotes():

    if "user" not in session:
        return redirect(url_for("login"))

    username = session["user"]

    # try:
    with open("notes.json", "r") as file:
            posts = json.load(file)
    # except FileNotFoundError:
        # posts = []

    user_notes = []
    # user_title = []
    for user in posts:
        if user["username"] == username:

            # user_notes.append(user["title"])
            for u in user["content"]:  
                user_notes.append(u)
            break
    # sum = user_notes.
    # print(sum)

    # h = type(user_notes[0])

    return render_template("allnotes.html", username=username, notes=user_notes)



@app.route("/delpost/<title>",methods=["GET", "POST"])
def delpost(title):
        
        if "user" not in session:
           
            return redirect(url_for("login"))

   
        if request.method == "POST":
            print("hello")
            
            print(title)
            print("kkk")
            try:
                with open("notes.json", "r") as file:
                   posts = json.load(file)
            except FileNotFoundError:
                
                posts = []
            for user in posts:
                username = session["user"]
                if user["username"] == username: 
                    for con in user["content"]:
                        if con["title"] == title:
                           print(con["title"], "ankur")
                           user["content"].remove(con) 
                           with open("notes.json", "w") as file:
                                json.dump(posts, file, indent=4)
                                print("del")
                           return render_template("dashboard.html")


        return render_template("dashboard.html")      

@app.route("/editpost/<data>",methods=["GET", "POST"])
def epost(data):
        
        if "user" not in session:
           
            return redirect(url_for("login"))

   
        if request.method == "POST":
            print("hello")
            print(data)
            data = data.strip()
            datal = data.split(",")
            # print(datal)
            # print(title)
            # print("kkk")
            try:
                with open("notes.json", "r") as file:
                   posts = json.load(file)
            except FileNotFoundError:
                
                posts = []
            for user in posts:
                username = session["user"]
                if user["username"] == username: 
                    for con in user["content"]:
                        if con["title"] == datal[1]:
                        #    print("found")
                        #    print(con["title"], "ankur")
                           con["content"]  = datal[0]
                           with open("notes.json", "w") as file:
                                json.dump(posts, file, indent=4)
                                print("del")
                           return render_template("dashboard.html")


        return render_template("dashboard.html")      


if __name__ == '__main__':
    app.run(debug=True)